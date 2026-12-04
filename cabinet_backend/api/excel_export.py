"""Excel (.xlsx) export of cases, invoices and payments for the accountant.

Written with the standard library (Office Open XML in a zip): no extra dependency, text cells are
inline strings (never formulas), so exported values cannot execute in a spreadsheet.
"""
import io
import re
import zipfile
from datetime import date, datetime
from decimal import Decimal
from xml.sax.saxutils import escape

from django.http import HttpResponse
from django.utils import timezone
from rest_framework.decorators import api_view, permission_classes
from rest_framework.response import Response

from .permissions import LaboratoryResourcePermission

_ILLEGAL = re.compile('[\x00-\x08\x0b\x0c\x0e-\x1f￾￿]')
# Style ids from styles.xml below: 1 header, 2 money, 3 date, 4 date-time.
HEADER, MONEY, DAY, MOMENT = 1, 2, 3, 4
_EPOCH = datetime(1899, 12, 30)


class ExportPermission(LaboratoryResourcePermission):
    def has_permission(self, request, view):
        view.read_roles = view.write_roles = {'MANAGER', 'COMPTABILITE'}
        return super().has_permission(request, view)


def _column(index):
    name = ''
    index += 1
    while index:
        index, rest = divmod(index - 1, 26)
        name = chr(65 + rest) + name
    return name


def _cell(ref, value, header=False):
    if value is None or value == '':
        return ''
    if isinstance(value, bool):
        value = 'Oui' if value else 'Non'
    if isinstance(value, datetime):
        local = timezone.localtime(value).replace(tzinfo=None) if timezone.is_aware(value) else value
        serial = (local - _EPOCH).total_seconds() / 86400
        return f'<c r="{ref}" s="{MOMENT}"><v>{serial:.10f}</v></c>'
    if isinstance(value, date):
        return f'<c r="{ref}" s="{DAY}"><v>{(datetime(value.year, value.month, value.day) - _EPOCH).days}</v></c>'
    if isinstance(value, Decimal):
        return f'<c r="{ref}" s="{MONEY}"><v>{value:.2f}</v></c>'
    if isinstance(value, int):
        return f'<c r="{ref}"><v>{value}</v></c>'
    text = escape(_ILLEGAL.sub('', str(value)))[:32767]
    style = f' s="{HEADER}"' if header else ''
    return f'<c r="{ref}" t="inlineStr"{style}><is><t xml:space="preserve">{text}</t></is></c>'


def _sheet(headers, rows, widths):
    lines = []
    for number, row in enumerate([headers, *rows], start=1):
        cells = ''.join(_cell(f'{_column(i)}{number}', value, header=number == 1) for i, value in enumerate(row))
        lines.append(f'<row r="{number}">{cells}</row>')
    cols = ''.join(f'<col min="{i}" max="{i}" width="{w}" customWidth="1"/>' for i, w in enumerate(widths, start=1))
    last = f'{_column(len(headers) - 1)}{max(1, len(rows) + 1)}'
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            '<sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/>'
            f'</sheetView></sheetViews><cols>{cols}</cols><sheetData>{"".join(lines)}</sheetData>'
            f'<autoFilter ref="A1:{last}"/></worksheet>')


STYLES = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
    '<numFmts count="3"><numFmt numFmtId="164" formatCode="#,##0.00"/><numFmt numFmtId="165" formatCode="dd/mm/yyyy"/>'
    '<numFmt numFmtId="166" formatCode="dd/mm/yyyy hh:mm"/></numFmts>'
    '<fonts count="2"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><name val="Calibri"/></font></fonts>'
    '<fills count="3"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill>'
    '<fill><patternFill patternType="solid"><fgColor rgb="FFE2E8F0"/></patternFill></fill></fills>'
    '<borders count="1"><border/></borders><cellStyleXfs count="1"><xf/></cellStyleXfs>'
    '<cellXfs count="5"><xf/><xf fontId="1" fillId="2" applyFont="1" applyFill="1"/>'
    '<xf numFmtId="164" applyNumberFormat="1"/><xf numFmtId="165" applyNumberFormat="1"/>'
    '<xf numFmtId="166" applyNumberFormat="1"/></cellXfs>'
    '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>')


def build_workbook(sheets):
    """sheets: list of (name, headers, rows, widths). Returns .xlsx bytes."""
    output = io.BytesIO()
    with zipfile.ZipFile(output, 'w', zipfile.ZIP_DEFLATED) as book:
        overrides = ''.join(f'<Override PartName="/xl/worksheets/sheet{i}.xml" ContentType="application/'
                            'vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>' for i in range(1, len(sheets) + 1))
        book.writestr('[Content_Types].xml', '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
            '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
            f'{overrides}</Types>')
        book.writestr('_rels/.rels', '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
            '</Relationships>')
        entries = ''.join(f'<sheet name="{escape(name)}" sheetId="{i}" r:id="rId{i}"/>' for i, (name, *_) in enumerate(sheets, start=1))
        filters = ''.join(f'<definedName name="_xlnm._FilterDatabase" localSheetId="{i}" hidden="1">'
                          f"'{escape(name)}'!$A$1:${_column(len(headers) - 1)}${max(1, len(rows) + 1)}</definedName>"
                          for i, (name, headers, rows, _) in enumerate(sheets))
        book.writestr('xl/workbook.xml', '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            f'<sheets>{entries}</sheets><definedNames>{filters}</definedNames></workbook>')
        relations = ''.join(f'<Relationship Id="rId{i}" Type="http://schemas.openxmlformats.org/officeDocument/2006/'
                            f'relationships/worksheet" Target="worksheets/sheet{i}.xml"/>' for i in range(1, len(sheets) + 1))
        styles_id = len(sheets) + 1
        book.writestr('xl/_rels/workbook.xml.rels', '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            f'{relations}<Relationship Id="rId{styles_id}" Type="http://schemas.openxmlformats.org/officeDocument/2006/'
            'relationships/styles" Target="styles.xml"/></Relationships>')
        book.writestr('xl/styles.xml', STYLES)
        for i, (_, headers, rows, widths) in enumerate(sheets, start=1):
            book.writestr(f'xl/worksheets/sheet{i}.xml', _sheet(headers, rows, widths))
    return output.getvalue()


SERVICES = {'STANDARD': 'Standard (J+4)', 'EXPRESS': 'Express (J+2)', 'NEXT_DAY': 'Lendemain (J+1)'}
PAYMENT_STATUS = {'PAYEE': 'Payée', 'PARTIELLE': 'Partielle', 'IMPAYEE': 'Impayée', 'TROP_PERCU': 'Trop-perçu'}


def _month(value):
    if not value:
        return None
    match = re.fullmatch(r'(\d{4})-(0[1-9]|1[0-2])', value)
    if not match:
        raise ValueError(value)
    return date(int(match.group(1)), int(match.group(2)), 1)


def export_sheets(month=None):
    from .models import FinanceInvoice, Payment, Prescription
    from .payments import invoice_balances
    statuses = dict(Prescription.Status.choices)
    cases = Prescription.objects.select_related('partner_clinic').order_by('-created_at', 'pk')
    invoices = FinanceInvoice.objects.select_related('period').order_by('-period__month', 'number')
    payments = (Payment.objects.select_related('clinic', 'reversal').prefetch_related('allocations__invoice')
                .order_by('-received_on', '-created_at', 'pk'))
    if month:
        cases = cases.filter(created_at__date__year=month.year, created_at__date__month=month.month)
        invoices = invoices.filter(period__month__year=month.year, period__month__month=month.month)
        payments = payments.filter(received_on__year=month.year, received_on__month=month.month)
    case_rows = [[str(order.pk)[:8].upper(), order.patient_ref, order.partner_clinic.name if order.partner_clinic_id else '',
                  order.dentist_name, order.material, order.tooth_number, order.shade,
                  SERVICES.get(order.delivery_service, order.delivery_service), statuses.get(order.status, order.status),
                  order.created_at, order.delivery_date, order.delivered_at,
                  order.base_amount, order.express_surcharge, order.total_price, order.invoiced_at]
                 for order in cases]
    invoices = list(invoices)
    balances = invoice_balances(invoices)
    invoice_rows = [[invoice.number, invoice.clinic_name, invoice.period.month.strftime('%m/%Y'), invoice.issued_at,
                     len(invoice.lines or []), invoice.base_amount, invoice.express_surcharge, invoice.total_amount,
                     balances[invoice.pk]['paid_amount'], balances[invoice.pk]['credited_amount'],
                     balances[invoice.pk]['balance'], balances[invoice.pk]['due_date'],
                     PAYMENT_STATUS.get(balances[invoice.pk]['payment_status'], balances[invoice.pk]['payment_status'])]
                    for invoice in invoices]
    methods = dict(Payment._meta.get_field('method').choices)
    payment_rows = []
    for payment in payments:
        reversal = getattr(payment, 'reversal', None)
        payment_rows.append([payment.received_on, payment.clinic.name, methods.get(payment.method, payment.method),
                             payment.reference, payment.bank, payment.due_on, payment.amount,
                             ', '.join(sorted(a.invoice.number for a in payment.allocations.all())),
                             'Annulé (' + reversal.get_reason_display() + ')' if reversal else 'Encaissé', payment.notes])
    return [
        ('Cas', ['N° dossier', 'Réf. patient', 'Cabinet', 'Dentiste', 'Matériau', 'Dent', 'Teinte', 'Service', 'Statut',
                 'Reçu le', 'Livraison prévue', 'Livré le', 'Base MAD', 'Urgence MAD', 'Total MAD', 'Facturé le'],
         case_rows, [11, 14, 24, 20, 14, 6, 7, 16, 24, 16, 14, 16, 12, 12, 12, 16]),
        ('Factures', ['N° facture', 'Cabinet', 'Période', 'Émise le', 'Nb cas', 'Base MAD', 'Urgence MAD', 'Total MAD',
                      'Payé MAD', 'Avoirs MAD', 'Solde MAD', 'Échéance', 'Statut'],
         invoice_rows, [22, 24, 9, 16, 7, 12, 12, 12, 12, 12, 12, 11, 11]),
        ('Paiements', ['Reçu le', 'Cabinet', 'Mode', 'Référence', 'Banque', 'Échéance LCN', 'Montant MAD',
                       'Factures réglées', 'État', 'Notes'],
         payment_rows, [11, 24, 10, 16, 16, 12, 13, 28, 22, 30]),
    ]


@api_view(['GET'])
@permission_classes([ExportPermission])
def excel_export(request):
    try:
        month = _month(request.query_params.get('month', ''))
    except ValueError:
        return Response({'month': ['Use the YYYY-MM month format.']}, status=400)
    content = build_workbook(export_sheets(month))
    suffix = month.strftime('%Y-%m') if month else timezone.localdate().strftime('%Y-%m-%d')
    response = HttpResponse(content, content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    response['Content-Disposition'] = f'attachment; filename="gestion-labo-{request.tenant.schema_name}-{suffix}.xlsx"'
    response['Cache-Control'] = 'no-store'
    return response

from rest_framework.permissions import BasePermission, SAFE_METHODS
from customers.models import PlatformAccount


def actor_role(request):
    user = request.user
    if not user or not user.is_authenticated:
        return None
    if isinstance(user, PlatformAccount):
        return user.workstation_role if user.role == 'LAB' else user.role
    if user.is_superuser:
        return 'MANAGER'
    from .models import EmployeeProfile
    role = EmployeeProfile.objects.filter(user_id=user.pk).values_list('role', flat=True).first()
    return 'COURIER' if role == 'COURSIER' else role


PRODUCTION_ROLES = ('RECEPTION', 'CAO', 'FAO', 'QUALITE')


def employee_roles(employee):
    """Main post first, then the secondary production posts (Step 8.11)."""
    extra = [r for r in (employee.secondary_roles or []) if r in PRODUCTION_ROLES and r != employee.role]
    return (employee.role, *extra)


def actor_roles(request):
    """The posts this actor may act as: the main post, plus a technician's secondary posts.

    Managers, accounting and couriers keep their single role. Secondary posts come from the
    planner profile linked to the account, so the manager controls them from Personnel.
    """
    role = actor_role(request)
    if role not in PRODUCTION_ROLES:
        return (role,) if role else ()
    from .models import EmployeeProfile
    user = request.user
    lookup = {'platform_account_id': user.pk} if isinstance(user, PlatformAccount) else {'user_id': user.pk}
    extra = EmployeeProfile.objects.filter(**lookup).values_list('secondary_roles', flat=True).first() or []
    return (role, *[r for r in extra if r in PRODUCTION_ROLES and r != role])


def can_operate_task(task, request, role=None):
    """Assignment permission only; task readiness is checked separately."""
    roles = (role,) if isinstance(role, str) else tuple(role or actor_roles(request))
    if 'MANAGER' in roles:
        return True
    employee = task.assigned_employee
    if not employee or task.required_role not in roles:
        return False
    return (employee.platform_account_id == request.user.pk
            if isinstance(request.user, PlatformAccount) else employee.user_id == request.user.pk)

class TenantMemberPermission(BasePermission):
    message = 'Authenticated membership of this laboratory is required.'

    def has_permission(self, request, view):
        tenant = getattr(request, 'tenant', None)
        user = request.user
        if tenant is None or tenant.schema_name == 'public' or not tenant.is_active or not user.is_authenticated:
            return False
        if isinstance(user, PlatformAccount):
            return user.is_active and user.role in {'LAB', 'COURIER'} and user.laboratory_id == tenant.pk
        return actor_role(request) is not None


class LaboratoryResourcePermission(TenantMemberPermission):
    def has_permission(self, request, view):
        if not super().has_permission(request, view):
            return False
        role = actor_role(request)
        if role == 'COURIER':
            return False
        if request.method in SAFE_METHODS:
            return role in getattr(view, 'read_roles', {'MANAGER', 'RECEPTION', 'CAO', 'FAO', 'QUALITE', 'COMPTABILITE'})
        return role in getattr(view, 'write_roles', {'MANAGER'})

class PrescriptionPermission(TenantMemberPermission):
    pass


DemoTenantPermission = LaboratoryResourcePermission


class CapacityPreviewPermission(TenantMemberPermission):
    """Same creation scope, including linked dentists, with no list access."""
    def has_permission(self, request, view):
        tenant, user = getattr(request, 'tenant', None), request.user
        if not tenant or tenant.schema_name == 'public' or not tenant.is_active or not user.is_authenticated:
            return False
        if isinstance(user, PlatformAccount) and user.role == 'DENTIST':
            from .models import PartnerClinic
            return user.is_active and PartnerClinic.objects.filter(platform_dentist=user).exists()
        return super().has_permission(request, view) and actor_role(request) in {'MANAGER', 'RECEPTION'}

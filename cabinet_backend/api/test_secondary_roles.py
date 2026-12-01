"""Step 8.11: secondary posts, reassignment suggestions, "Mon planning" and manager interventions."""
from datetime import datetime, timedelta, timezone as utc
from unittest.mock import patch
import uuid

from django.utils import timezone

from .case_commands import acting_role, execute_case_command
from .models import EmployeeProfile
from .permissions import employee_roles
from .planning import qualified
from .planning_models import EmployeeAvailability, PlanningEvent, PlanningTask
from .test_work_queue import WorkQueueTests


WEDNESDAY_10H = datetime(2026, 11, 25, 10, tzinfo=utc.utc)  # inside default working hours (UTC+0 in November)


class SecondaryRoleTests(WorkQueueTests):
    def at_work_hours(self):
        clock = patch('django.utils.timezone.now', return_value=WEDNESDAY_10H)
        clock.start()
        self.addCleanup(clock.stop)

    def technician(self, role, secondary=(), name=None):
        account = self.account(role) if name is None else None
        if name is not None:
            from customers.models import PlatformAccount
            from django_tenants.utils import schema_context
            with schema_context('public'):
                account = PlatformAccount.objects.create(name=name, login_key='sec-' + uuid.uuid4().hex,
                    role='LAB', workstation_role=role, laboratory=self.tenant)
        employee = self.employee(role, account=account)
        employee.secondary_roles = list(secondary)
        employee.save(update_fields=['secondary_roles'])
        return account, employee

    def test_profile_validation_keeps_only_real_extra_posts(self):
        _, employee = self.technician('CAO')
        url = f'/api/employee-profiles/{employee.pk}/'
        self.assertEqual(self.client.patch(url, {'secondary_roles': ['FAO', 'PILOTE']}, format='json').status_code, 400)
        response = self.client.patch(url, {'secondary_roles': ['FAO', 'CAO', 'FAO', 'QUALITE']}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        employee.refresh_from_db()
        self.assertEqual(employee.secondary_roles, ['FAO', 'QUALITE'])  # main post and duplicates removed
        self.assertEqual(employee_roles(employee), ('CAO', 'FAO', 'QUALITE'))

    def test_queue_ownership_and_operation_through_a_secondary_post(self):
        multi_account, multi = self.technician('CAO', ['FAO'], name='Multi CAO FAO')
        single_account, _ = self.technician('CAO', name='Single CAO')
        order = self.order('PREPARATION_CNC')
        self.task(order, assigned_employee=multi, status='READY')
        rows = self.queue(multi_account)
        row = rows[str(order.pk)]
        self.assertEqual(row['group'], 'TODO')
        self.assertTrue(row['task']['can_operate'])
        self.assertEqual(row['acting_role'], 'FAO')
        self.assertNotIn(str(order.pk), self.queue(single_account))

    def test_commands_act_as_the_post_that_owns_the_step(self):
        order = self.order('PREPARATION_CNC')
        task = order.planning_tasks.filter(workflow_step=order.status).latest('generation')
        self.assertEqual(acting_role(order, 'advance', {}, ('CAO', 'FAO')), 'FAO')
        self.assertEqual(acting_role(order, 'planning-start', {'task': str(task.pk)}, ('CAO', 'FAO')), 'FAO')
        self.assertEqual(acting_role(order, 'advance', {}, ('CAO',)), 'CAO')
        self.assertEqual(acting_role(order, 'advance', {}, 'CAO'), 'CAO')  # legacy single-role callers
        self.assertEqual(acting_role(order, 'advance', {}, ('MANAGER',)), 'MANAGER')

    def test_secondary_post_technician_starts_own_task_and_audit_names_the_post(self):
        self.at_work_hours()
        account, employee = self.technician('CAO', ['FAO'], name='Starter CAO FAO')
        order = self.order('PREPARATION_CNC')
        task = self.task(order, assigned_employee=employee, status='READY', planned_start=timezone.now() - timedelta(minutes=1),
                         planned_end=timezone.now() + timedelta(minutes=30))
        self.client.force_authenticate(account)
        response = self.client.post(f'/api/prescriptions/{order.pk}/command/', {'action': 'planning-start', 'data': {'task': str(task.pk)}},
                                    format='json', HTTP_IDEMPOTENCY_KEY=str(uuid.uuid4()))
        self.assertEqual(response.status_code, 200, getattr(response, 'data', None))
        task.refresh_from_db()
        self.assertEqual(task.status, 'IN_PROGRESS')
        single, _ = self.technician('CAO', name='Other single CAO')
        self.client.force_authenticate(self.manager)  # fixtures advance cases as the manager
        other = self.order('PREPARATION_CNC')
        other_task = self.task(other, assigned_employee=employee, status='READY')
        self.client.force_authenticate(single)
        refused = self.client.post(f'/api/prescriptions/{other.pk}/command/', {'action': 'planning-start', 'data': {'task': str(other_task.pk)}},
                                   format='json', HTTP_IDEMPOTENCY_KEY=str(uuid.uuid4()))
        self.assertEqual(refused.status_code, 400)

    def test_planner_counts_secondary_posts_as_eligible(self):
        _, multi = self.technician('CAO', ['FAO'], name='Planner multi')
        _, single = self.technician('CAO', name='Planner single')
        task = PlanningTask(required_role='FAO', required_qualifications=[])
        now = timezone.now()
        multi = EmployeeProfile.objects.prefetch_related('planning_qualifications').get(pk=multi.pk)
        single = EmployeeProfile.objects.prefetch_related('planning_qualifications').get(pk=single.pk)
        self.assertTrue(qualified(multi, task, now))
        self.assertFalse(qualified(single, task, now))

    def test_reassignment_suggestions_rank_present_people_and_are_manager_only(self):
        fao_account, absent = self.technician('FAO', name='Absent FAO')
        _, present = self.technician('FAO', name='Present FAO')
        _, multi = self.technician('CAO', ['FAO'], name='Helper CAO FAO')
        _, cao_only = self.technician('CAO', name='CAO only')
        EmployeeAvailability.objects.create(employee=absent, availability_type='ABSENCE', starts_at=timezone.now() - timedelta(hours=1),
                                            ends_at=timezone.now() + timedelta(days=3), notes='Congé maladie')
        order = self.order('PREPARATION_CNC')
        task = self.task(order, assigned_employee=absent, status='SCHEDULED', locked=True)
        response = self.client.get(f'/api/planning/tasks/{task.pk}/suggestions/')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertTrue(response.data['movable'])
        names = {row['name']: row for row in response.data['results']}
        self.assertIn('Present FAO', names)
        self.assertIn('Helper CAO FAO', names)
        self.assertTrue(names['Helper CAO FAO']['via_secondary'])
        self.assertNotIn('Absent FAO', names)
        self.assertNotIn('CAO only', names)
        self.client.force_authenticate(fao_account)
        self.assertEqual(self.client.get(f'/api/planning/tasks/{task.pk}/suggestions/').status_code, 403)
        # The manager's Personnel view lists the task under the absent person.
        self.client.force_authenticate(self.manager)
        rows = {row['id']: row for row in self.client.get('/api/personnel/').data['employees']}
        self.assertEqual([t['id'] for t in rows[absent.pk]['to_reassign']], [str(task.pk)])
        self.assertEqual(rows[present.pk]['to_reassign'], [])
        self.assertIsNotNone(multi.pk and cao_only.pk)

    def test_mon_planning_returns_only_the_technicians_own_tasks(self):
        account, mine = self.technician('FAO', name='Me FAO')
        _, other = self.technician('FAO', name='Other FAO')
        first, second = self.order('PREPARATION_CNC'), self.order('PREPARATION_CNC')
        own = self.task(first, assigned_employee=mine, status='READY')
        self.task(second, assigned_employee=other, status='READY')
        self.client.force_authenticate(account)
        response = self.client.get('/api/planning/tasks/', {'employee': 'me'})
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual([row['id'] for row in response.data['results']], [str(own.pk)])
        self.client.force_authenticate(self.manager)  # a manager with no planner profile gets nothing, not everything
        self.assertEqual(self.client.get('/api/planning/tasks/', {'employee': 'me'}).data['results'], [])

    def test_manager_intervention_on_a_technicians_task_is_recorded_with_its_reason(self):
        self.at_work_hours()
        _, employee = self.technician('FAO', name='Absent worker')
        order = self.order('PREPARATION_CNC')
        task = self.task(order, assigned_employee=employee, status='READY', planned_start=timezone.now() - timedelta(minutes=1),
                         planned_end=timezone.now() + timedelta(minutes=30))
        rows = self.queue()
        self.assertTrue(rows[str(order.pk)]['task']['intervention'])
        execute_case_command(order.pk, 'planning-start', {'task': str(task.pk), 'intervention_reason': 'Technicien absent, livraison urgente'},
                             f'platform:{self.manager.pk}:Queue MANAGER', 'MANAGER', uuid.uuid4())
        event = PlanningEvent.objects.get(kind='MANAGER_INTERVENTION', task=task)
        self.assertEqual(event.notes, 'Technicien absent, livraison urgente')
        self.assertEqual(event.payload['assignee'], employee.pk)

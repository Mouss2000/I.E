import unittest
from datetime import date
from prepare_v1_history import ensure_history_allowed, history_window, plan_cases

BASE = {'CABINET_SIMULATION': '1', 'POSTGRES_HOST': 'postgres', 'POSTGRES_DB': 'cabinet_demo', 'GESTION_LABO_HISTORY_OK': '1'}


class HistoryGuardTests(unittest.TestCase):
    def test_refused_without_flag_outside_container_or_on_another_database(self):
        ensure_history_allowed(BASE, container=True)
        for key, value in [('GESTION_LABO_HISTORY_OK', ''), ('CABINET_SIMULATION', '0'), ('POSTGRES_DB', 'cabinet'), ('POSTGRES_HOST', 'localhost')]:
            with self.assertRaises(RuntimeError):
                ensure_history_allowed({**BASE, key: value}, container=True)
        with self.assertRaises(RuntimeError):
            ensure_history_allowed(BASE, container=False)

    def test_window_is_working_days_of_the_two_previous_months_only(self):
        days = history_window(date(2026, 11, 27))
        self.assertEqual(days[0], date(2026, 9, 1))
        self.assertEqual(days[-1], date(2026, 10, 23))  # 24 Oct 2026 is a Saturday
        self.assertTrue(all(day.weekday() < 5 and day < date(2026, 11, 1) for day in days))

    def test_plan_is_deterministic_and_realistic(self):
        plan = plan_cases(date(2026, 11, 27))
        self.assertEqual(plan, plan_cases(date(2026, 11, 27)))
        self.assertEqual(len(plan), 39)  # all eligible working days (fewer than the 40 target)
        self.assertEqual(sum(item['rework'] for item in plan), 3)
        self.assertEqual(sum(item['late'] for item in plan), 6)
        self.assertFalse(any(item['late'] and item['rework'] for item in plan))
        self.assertEqual({item['service'] for item in plan} <= {'STANDARD', 'EXPRESS'}, True)
        self.assertEqual({item['clinic'] for item in plan}, {0, 1})


if __name__ == '__main__':
    unittest.main()

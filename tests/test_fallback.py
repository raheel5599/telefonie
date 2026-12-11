import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / 'deployment'))
import business_hours as hours
import pbx_routing as routes
import route_targets as targets
from test_pbx_routing import live, DEFAULT
from test_business_hours import execute, instant

LINE = routes.LINES[0]
PHONE = '+491705996911'

def with_fallback(target=PHONE, after=20, **extra):
    return hours.validate_profile({**hours.default_profile(), **extra, 'fallback': {'target': target, 'after': after}})

def run_after_dial(program, status):
    """Follow the program from the first Dial with the given DIALSTATUS; return the apps reached."""
    i = next(n for n, app in enumerate(program, 1) if app.startswith('Dial('))
    reached = [program[i - 1]]
    i += 1
    while i <= len(program):
        app = program[i - 1]
        if app.startswith('GotoIf($[${DIALSTATUS}=ANSWER]?'):
            if status == 'ANSWER':
                i = int(app.split('?')[1][:-1])
                continue
        else:
            reached.append(app)
            if app == 'Return()':
                break
        i += 1
    return reached

class FallbackTests(unittest.TestCase):
    def test_validation(self):
        self.assertEqual(with_fallback('0170 5996911')['fallback'], {'target': PHONE, 'after': 20})
        self.assertEqual(with_fallback('800', 30)['fallback'], {'target': '800', 'after': 30})
        for bad in ({'target': PHONE, 'after': 12}, {'target': PHONE}, {'target': '0900123456', 'after': 20},
                    {'target': '+4960316843466', 'after': 20}, {'target': PHONE, 'after': 20, 'x': 1}, 'yes'):
            with self.assertRaises(ValueError, msg=str(bad)):
                hours.validate_profile({**hours.default_profile(), 'fallback': bad})

    def test_no_fallback_keeps_plain_route(self):
        self.assertEqual(hours.compile_program(LINE, '100', hours.default_profile(), 1), ('Dial(PJSIP/100,30)', None, []))

    def test_fallback_only_after_unanswered_primary(self):
        app, context, program = hours.compile_program(LINE, '100', with_fallback(), 1)
        self.assertTrue(app.startswith('Gosub(tariq-hours-'))
        self.assertIn('Dial(PJSIP/100,20)', program)
        self.assertEqual(execute(program, instant('2026-11-08', '23:00')), 'open')  # no hours plan: always open
        for status in ('NOANSWER', 'BUSY', 'CHANUNAVAIL'):
            self.assertIn('Dial(Local/01705996911@outbound-de/n,30)', run_after_dial(program, status))
        self.assertNotIn('Dial(Local/01705996911@outbound-de/n,30)', run_after_dial(program, 'ANSWER'))

    def test_hours_still_close_before_fallback(self):
        p = with_fallback(enabled=True)
        _, _, program = hours.compile_program(LINE, '100', p, 1)
        self.assertEqual(execute(program, instant('2026-11-05', '18:00')), 'closed')
        self.assertEqual(execute(program, instant('2026-11-05', '10:00')), 'open')

    def test_fallback_must_differ_from_target(self):
        with self.assertRaises(ValueError):
            hours.compile_program(LINE, PHONE, with_fallback(), 1)

    def test_live_reading_uses_primary_target(self):
        _, context, program = hours.compile_program(LINE, '100', with_fallback(), 1)
        output = live(DEFAULT).replace("2. Dial(PJSIP/100,30)", "2. Gosub(" + context + "," + LINE + ",1)")
        output += "[ Context '" + context + "' created by 'pbx_config' ]\n  '" + LINE + "' => " + \
                  "\n".join(str(i) + ". " + app for i, app in enumerate(program, 1)) + "\n"
        self.assertEqual(routes.parse_live(output)[LINE], '100')

    def test_target_parsing_accepts_supported_ring_times(self):
        self.assertEqual(targets.target_from_dial('Dial(PJSIP/101,15)'), '101')
        self.assertEqual(targets.target_from_dial('Dial(Local/805@tariq-browser-incoming/n,25)'), '805')
        self.assertIsNone(targets.target_from_dial('Dial(PJSIP/101,45)'))
        with self.assertRaises(ValueError):
            targets.dial_app('101', 45)

if __name__ == '__main__':
    unittest.main()

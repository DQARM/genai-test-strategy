import argparse
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

spec = importlib.util.spec_from_file_location('evaluate', Path(__file__).with_name('evaluate.py'))
ev = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ev)


class EvaluationIntegrityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.skill = self.base / 'skill'
        self.skill.mkdir()
        (self.skill / 'SKILL.md').write_text('fixture skill', encoding='utf-8')
        self.out = self.base / 'run'

    def stage(self):
        ev.stage(argparse.Namespace(out=self.out, strategy=self.skill, review=self.skill, cases=['case-01']))

    def grade(self, status='pass'):
        (self.out / 'responses' / 'case-01.md').write_text('Observed response: equal is unresolved.', encoding='utf-8')
        path = self.out / 'grading' / 'case-01.json'
        g = ev.read(path)
        g.update(grader='test evaluator', model='unknown', settings='unknown', contamination=False,
                 transcript_sha256=ev.sha(self.out / 'responses/case-01.md'))
        for check in g['checks']:
            check.update(status=status, evidence='equal is unresolved.', reason='Fixture grade for integrity test only')
        ev.write(path, g)
        return path, g

    def test_inputs_are_isolated_and_missing_run_is_not_pass(self):
        self.stage()
        self.assertEqual({p.name for p in (self.out / 'tasks' / 'case-01').iterdir()}, {'task.txt', 'draft.md'})
        result = ev.score(self.out)
        self.assertEqual(result['counts']['NOT_RUN'], 1)
        self.assertEqual(result['counts']['PASS'], 0)
        self.assertEqual(result['core_total'], len(ev.read(ev.HERE / 'suite.json')['cases']))
        self.assertEqual(len(result['not_selected']), result['core_total'] - 1)
        self.assertEqual(result['selected_total'], 1)

    def test_existing_output_is_never_overwritten(self):
        self.out.mkdir()
        sentinel = self.out / 'notes.txt'
        sentinel.write_text('user work', encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'already exists'): self.stage()
        self.assertEqual(sentinel.read_text(), 'user work')

    def test_changed_task_is_rejected(self):
        self.stage()
        (self.out / 'tasks' / 'case-01' / 'draft.md').write_text('changed', encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'Input changed'): ev.score(self.out)

    def test_grade_requires_real_excerpt_and_all_checks(self):
        self.stage()
        path, grade = self.grade()
        self.assertEqual(ev.score(self.out)['counts']['PASS'], 1)
        grade['checks'][0]['evidence'] = 'not in the response'
        ev.write(path, grade)
        with self.assertRaisesRegex(ValueError, 'verbatim evidence'): ev.score(self.out)
        grade['checks'].pop()
        ev.write(path, grade)
        with self.assertRaisesRegex(ValueError, 'IDs mismatch'): ev.score(self.out)

    def test_incomplete_fail_and_contamination_are_separate(self):
        self.stage()
        path, grade = self.grade('unassessed')
        self.assertEqual(ev.score(self.out)['counts']['INCOMPLETE'], 1)
        grade['checks'][0]['status'] = 'fail'
        ev.write(path, grade)
        self.assertEqual(ev.score(self.out)['counts']['FAIL'], 1)
        grade['contamination'] = True
        ev.write(path, grade)
        self.assertEqual(ev.score(self.out)['counts']['CONTAMINATED'], 1)

    def test_path_escape_is_rejected(self):
        with self.assertRaises(ValueError): ev.inside(self.base, '../outside')
        with self.assertRaises(ValueError): ev.inside(self.base, str(self.base.absolute()))


    def stage_workspace(self):
        (self.skill / 'scripts').mkdir()
        (self.skill / 'scripts/qa_project.py').write_bytes((Path(__file__).resolve().parent.parent / 'scripts/qa_project.py').read_bytes())
        ev.stage(argparse.Namespace(out=self.out, strategy=self.skill, review=self.skill, cases=['case-09']))

    def test_run_paths_are_portable_and_legacy_tool_key_is_readable(self):
        self.stage_workspace()
        run = ev.read(self.out / 'run.json')
        case = run['cases'][0]
        self.assertEqual(case['workspace']['path'], 'workspaces/case-09/project')
        self.assertIn('tasks/case-09/task.txt', case['inputs'])
        files = run['skills']['strategy']['files']
        self.assertIn('scripts/qa_project.py', files)
        files[r'scripts\qa_project.py'] = files.pop('scripts/qa_project.py')
        ev.write(self.out / 'run.json', run)
        self.assertEqual(ev.capture(self.out)['captured'], ['case-09'])

    def test_missing_or_conflicting_tool_hash_never_permits_capture(self):
        self.stage_workspace()
        run = ev.read(self.out / 'run.json')
        files = run['skills']['strategy']['files']
        for keys in ({**files, r'scripts\qa_project.py': '0' * 64}, {},
                     {r'scripts\qa_project.py': '0' * 64}):
            with self.subTest(keys=keys):
                run['skills']['strategy']['files'] = keys
                ev.write(self.out / 'run.json', run)
                with self.assertRaisesRegex(ValueError, 'tool version changed'):
                    ev.capture(self.out)
                self.assertFalse((self.out / 'artifacts').exists())

    def test_workspace_capture_preserves_seed_and_records_real_changes(self):
        self.stage_workspace()
        project = self.out / 'workspaces/case-09/project'
        seed = (self.out / 'tasks/case-09/project.json').read_bytes()
        casefile = project / 'qa/cases/TC-001.json'
        case = ev.read(casefile); case['revision'] += 1; ev.write(casefile, case)
        ev.capture(self.out)
        capture = ev.read(self.out / 'artifacts/case-09/capture.json')
        self.assertIn('qa/cases/TC-001.json', capture['changed'])
        self.assertNotIn('qa/baselines/BL-001.json', capture['changed'])
        self.assertEqual(seed, (self.out / 'tasks/case-09/project.json').read_bytes())
        self.assertNotEqual(capture['checks']['baseline-gate']['returncode'], 0)
        with self.assertRaisesRegex(ValueError, 'already exists'): ev.capture(self.out)

    def test_workspace_artifacts_cannot_replace_an_empty_response(self):
        self.stage_workspace()
        ev.capture(self.out)
        artifact = self.out / 'artifacts/case-09/capture.json'
        grade_path = self.out / 'grading/case-09.json'
        grade = ev.read(grade_path)
        grade.update(grader='fixture', model='unknown', settings='unknown', contamination=False)
        for check in grade['checks']:
            check.update(status='pass', reason='fixture', evidence='"case_id": "case-09"',
                         artifact_refs=[{'path': 'artifacts/case-09/capture.json', 'sha256': ev.sha(artifact)}])
        ev.write(grade_path, grade)
        transcript = self.out / 'responses/case-09.md'
        for content in (None, '', '  \n\t', 'The actual response'):
            with self.subTest(content=content):
                if content is not None:
                    transcript.write_text(content, encoding='utf-8')
                    grade['transcript_sha256'] = ev.sha(transcript)
                    ev.write(grade_path, grade)
                self.assertEqual(ev.score(self.out)['cases'][0]['outcome'],
                                 'PASS' if content and content.strip() else 'NOT_RUN')

    def test_workspace_grade_requires_captured_evidence_and_matching_hash(self):
        self.stage_workspace(); ev.capture(self.out)
        (self.out / 'responses/case-09.md').write_text('response', encoding='utf-8')
        path = self.out / 'grading/case-09.json'; grade = ev.read(path)
        grade.update(grader='fixture', model='unknown', settings='unknown', contamination=False)
        grade['transcript_sha256'] = ev.sha(self.out / 'responses/case-09.md')
        for check in grade['checks']: check.update(status='pass', evidence='response', reason='fixture')
        ev.write(path, grade)
        with self.assertRaisesRegex(ValueError, 'need captured file'): ev.score(self.out)
        artifact = self.out / 'artifacts/case-09/capture.json'
        for check in grade['checks']: check['artifact_refs'] = [{'path': 'artifacts/case-09/capture.json', 'sha256': ev.sha(artifact)}]
        ev.write(path, grade)
        self.assertEqual(ev.score(self.out)['counts']['PASS'], 1)
        artifact.write_text('{}', encoding='utf-8')
        with self.assertRaisesRegex(ValueError, 'Captured evidence changed'): ev.score(self.out)

    def test_new_grade_requires_full_hash_even_when_previous_score_exists(self):
        self.stage()
        path, grade = self.grade()
        ev.write(self.out / "score.json", ev.score(self.out))
        del grade["transcript_sha256"]
        ev.write(path, grade)
        with self.assertRaisesRegex(ValueError, "transcript"):
            ev.score(self.out)

    def test_legacy_score_can_verify_unmodified_response_only(self):
        self.stage()
        path, grade = self.grade()
        expected = ev.score(self.out)
        run = ev.read(self.out / "run.json")
        del run["grading_policy"], grade["transcript_sha256"]
        ev.write(self.out / "run.json", run)
        ev.write(path, grade)
        self.assertEqual(ev.score(self.out)["counts"]["INCOMPLETE"], 1)
        ev.write(self.out / "score.json", expected)
        self.assertEqual(ev.score(self.out), expected)
        with (self.out / "responses/case-01.md").open("ab") as out:
            out.write(b"\r\n")
        with self.assertRaisesRegex(ValueError, "transcript"):
            ev.score(self.out)

    def test_audit_07_missing_grade_is_incomplete_after_response(self):
        self.stage()
        path, _ = self.grade()
        path.unlink()
        result = ev.score(self.out)
        self.assertEqual(result["cases"][0]["outcome"], "INCOMPLETE")
        self.assertEqual(result["counts"]["NOT_RUN"], 0)
        (self.out / "responses/case-01.md").write_text("   \n", encoding="utf-8")
        self.assertEqual(ev.score(self.out)["counts"]["NOT_RUN"], 1)

    def test_audit_08_response_changed_outside_excerpt_needs_regrading(self):
        self.stage()
        self.grade()
        self.assertEqual(ev.score(self.out)["counts"]["PASS"], 1)
        with (self.out / "responses/case-01.md").open("a", encoding="utf-8") as out:
            out.write("\nCorrection: accept equality without a decision.\n")
        with self.assertRaisesRegex(ValueError, "transcript|response"):
            ev.score(self.out)


if __name__ == '__main__':
    unittest.main()

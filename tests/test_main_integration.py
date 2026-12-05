"""Offline orchestration tests with fixed metadata and controlled failures."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import main


def paper(i):
    return dict(arxiv_id=f'2401.{i:05d}', title=f'Fixture {i}',
                abstract='We study a system. We measure an outcome.',
                url=f'https://arxiv.org/abs/2401.{i:05d}')




class IntegrationTests(unittest.TestCase):
    def test_input_shape_and_validation(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'input.json'
            path.write_text(json.dumps([{'question':' Umm, why? ', 'papers':None}]))
            self.assertEqual(main.load_requests(path), [{'question':'Umm, why?', 'papers':[]}])
            for bad in ({}, [], [{'question':''}], [{'question':'Why?', 'papers':[2]}]):
                path.write_text(json.dumps(bad))
                with self.assertRaises(ValueError):
                    main.load_requests(path)

    def test_verified_api_data_overrides_supplied_title(self):
        canonical = paper(1)
        records = main.merge_candidate_papers([], [dict(status='verified', paper=canonical,
                     input={'doi':'10.48550/arXiv.2401.00001', 'title':'Wrong title'})])
        self.assertEqual(records[0]['title'], canonical['title'])
        self.assertEqual(records[0]['sources'], ['user_recommended'])

    @patch('main.verify_recommended_papers', side_effect=ConnectionError('Rate limited'))
    def test_network_failure_is_unknown_not_broken(self, verify):
        items=['10.48550/arXiv.2401.00001']
        verified,error=main.verify_user_papers(items)
        self.assertEqual(main.build_doi_statuses(items,verified,error,{})[0]['status'], 'verification_error')

    def test_real_but_unrelated_and_broken_dois(self):
        p=paper(1)
        checks=main.build_doi_statuses(['one','two'], [dict(status='verified',input='one',paper=p),
                    dict(status='broken',input='two',paper=None)], None,
                    dict(excluded_papers=[dict(p,reason='Wrong application.')]))
        self.assertEqual([c['status'] for c in checks], ['real_but_irrelevant','broken'])
        self.assertEqual(checks[0]['reason'],'Wrong application.')




if __name__=='__main__':
    unittest.main()

# Test report

## Backend

`PYTHONPATH=../../src:. python3 -m pytest -q --tb=line` in `web/backend`

Result: 693 passed.

Included:

- `tests/test_ai_company.py::test_company_department_assignment_and_delete_stay_inside_the_tenant`
- Existing company isolation tests in `tests/test_ai_company.py`
- Existing hybrid OS tests in `tests/test_hybrid_os.py`

## Frontend

`npm run build` succeeded.

## Browser

Playwright opened the signed-in directory, opened the company workspace, and visited each company section. The company chat composer stayed visible on those sections.

Verified interactions:

- Add department, rename department, remove department
- Save company description
- Search and open dashboard
- Send a CEO request with no live model: the UI refused the request and did not mark it completed

Not verified in this environment:

- A completed CEO execution, because the local account catalog returned `liveAvailable: false`
- Production `narna.org`, because this change is not deployed

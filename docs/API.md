# REST API (`/api/v1`)

All endpoints except login require `Authorization: Bearer <token>`. Full interactive documentation is at `/docs`.
Validation errors return `422` with a body of the form `{"detail": "...", "errors": [{"path": "...", "message": "..."}]}`.

## Auth
| Method | Path | Description |
|--------|------|-------------|
| POST | `/auth/login` | `{username, password}` → `{access_token, user}` |
| POST | `/auth/token` | OAuth2 form login (for Swagger) |
| GET  | `/auth/me` | Current user with permissions and scope |
| GET  | `/auth/users` | Users list (for sharing) |

## Metadata
| Method | Path | Description |
|--------|------|-------------|
| GET | `/metadata/modules` | Reportable modules |
| GET | `/metadata/fields/{module}` | Approved fields (key, label, type, operators, aggregations, lookups) |
| GET | `/metadata/joins/{module}` | Approved related entities |
| GET | `/metadata/fields/{module}/{field}/values?search=` | Distinct lookup values (scoped) |
| GET | `/metadata/operators` | Operator, aggregation and date-token labels |
| GET | `/metadata/categories` | Report categories |

## Reports
| Method | Path | Description |
|--------|------|-------------|
| GET | `/reports?scope=all\|mine\|shared\|templates\|favorites&search=&module=&page=` | List |
| POST | `/reports` | Create `{name, description, category_id, visibility, is_template, is_draft, config}` |
| GET / PUT / DELETE | `/reports/{id}` | Read, update (bumps the version), soft delete |
| POST | `/reports/{id}/duplicate` | Copy owned by the caller |
| POST | `/reports/validate` | `{config, parameters}` → `{valid, errors, warnings}` |
| POST | `/reports/preview` | Run an unsaved config: `{config, page, page_size, search, sort_override, parameters}` |
| POST | `/reports/{id}/execute` | Run a saved report (same paging options) |
| POST | `/reports/{id}/export` | `{format: xlsx\|pdf\|csv, parameters}` → export job |
| POST | `/reports/export` | Ad-hoc export `{config, format, title}` |
| POST | `/reports/{id}/favorite` | Toggle favourite |
| PUT  | `/reports/{id}/share` | `{shares: [{user_id, can_view, can_edit, can_execute, can_export, can_schedule}], visibility}` |
| POST | `/reports/{id}/schedule` | Create schedule |
| GET  | `/reports/schedules` | List schedules |
| PUT / DELETE | `/reports/schedules/{id}` | Update or delete |
| POST | `/reports/schedules/{id}/run` | Run now |
| GET  | `/reports/execution-history?status=&execution_type=&report_id=&page=` | Audit log |
| GET  | `/reports/dashboard/stats` | Dashboard widgets |

## Exports
| Method | Path | Description |
|--------|------|-------------|
| GET | `/exports` | Recent exports of the caller |
| GET | `/exports/{id}` | Job status (`PENDING`, `RUNNING`, `COMPLETED`, `FAILED`) |
| GET | `/exports/{id}/download` | File download |

## AI
| Method | Path | Description |
|--------|------|-------------|
| GET  | `/ai/status` | Active provider and model |
| POST | `/ai/generate-report` | `{prompt, module?}` → proposed config with explanation (requires confirmation) |
| POST | `/ai/modify-report` | `{config, instruction}` → modified config and list of changes |
| POST | `/ai/chat` | `{message, config?}` → answer, or a generated or modified config |
| POST | `/ai/parse-filters` | `{module, prompt}` → filter group |
| POST | `/ai/summarize-report` | `{config \| report_id, parameters}` → summary from real results |
| POST | `/ai/detect-anomalies` | `{module?}` → findings to review |
| GET  | `/ai/report-suggestions?module=` | Recommendations |
| GET  | `/ai/history` | Caller's AI interactions |

## Administration (ADMIN)
`GET/POST /admin/users`, `PUT /admin/users/{id}`, `GET /admin/hierarchy`, `GET /admin/metadata/modules`,
`PUT /admin/metadata/fields/{id}`, `GET /admin/stats`.

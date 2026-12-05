# Changelog

## [v2.0.0]
- Додано імітацію надсилання підтвердження після збереження подання у версії `v2`.
- Додано параметр середовища `FAIL_CONFIRMATION` для симуляції збою підтвердження (повертає `503` після запису в БД, `GET /health` залишається `200`).
- Додано структуроване логування у форматі JSONL (`timestamp`, `version`, `request_id`, `event`, `status`, `submission_id`) та команду `analyze-logs` у CLI.
- Додано метрику `submission_requests_total` за `version` і `status` та конфігурацію Prometheus.

## [v1.0.0]
- Реалізовано сервіс приймання подань (`POST /submissions`, `GET /submissions/{id}`, `GET /health`) з валідацією `group_code` (`^SE-\d{2}$`), унікальністю `submission_key` у SQLite та ідемпотентним повтором (`200` з тим самим `id`).
- Додано CLI-утиліту (`run-tests` з таймаутом), базові тести `pytest`, `Dockerfile` та `docker-compose.yml`.
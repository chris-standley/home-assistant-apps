# Changelog

## 0.1.0

- Initial release. Paperless-ngx document management, wrapping the official
  `ghcr.io/paperless-ngx/paperless-ngx` image, with Redis running in the same
  container. SQLite database, documents and search index in the app's backed-up
  `/data` folder; drop folder at `share/paperless/consume`.

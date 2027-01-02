# CloudSwift PostgreSQL build

This build uses the application at the repository root. The image contains no project certificate or environment file. It expects the public CA certificate at runtime. Building the image does not start the server, import data or change Render.

## Local build and offline checks

Run from the repository root, using Docker Desktop with Linux containers. The Dockerfile-specific ignore file restricts COPY to named source files. Update it when adding runtime modules.

```powershell
docker build --platform linux/amd64 -f deploy/docker/Dockerfile -t cloudswift-review:setup .
docker run --rm --network none --entrypoint python cloudswift-review:setup -c "import pathlib, pg8000, crm_pg; files=list(pathlib.Path('.').rglob('*.py')); [compile(p.read_bytes(),str(p),'exec') for p in files]; print('Compiled',len(files),'Python files')"
docker run --rm --network none -e PORT=10000 --entrypoint caddy cloudswift-review:setup validate --config /opt/Caddyfile --adapter caddyfile
```

## Database prerequisites for a separate test environment

**Never run the initialization scripts on the existing team project.** They are for a new, isolated Supabase project with no cloudswift schema or crm_app role. Inspect the scripts as the project owner. No data or credentials are supplied.

1. Review and apply [01_schema.sql](postgres/01_schema.sql) once to create the 13 core tables, constraints, triggers and row security.
2. Review and apply [02_runtime.sql](postgres/02_runtime.sql) once to create the restricted runtime role and policies. Set its password privately, for example with the interactive psql command `\password crm_app` as the owner. Keep the owner password out of the application.
3. If the current API references `paste_review_previews`, apply [03_previews.sql](postgres/03_previews.sql) after the role exists. It adds a separate preview table. The 13-table check alone does not verify it.
4. Check the HOST and PROJECT constants in crm_pg.py. For a separate project change both in an isolated local copy before building. Do not use the team's connection settings for staging. Use its session pooler, port 5432, and the CA certificate for that project.
5. The policies give the runtime role access to shared CRM data. The UI has no individual sign-in. Use only fictional customers. Run one sync worker per database. Startup may update checkpoints.

## Optional local run against the isolated test project only

Copy [the blank environment template](docker/.env.example) outside Git to `$HOME/cloudswift-test.env`. Set the runtime password, Google API key and a random 43–128 character service key using letters, digits, underscores or hyphens. Store the public test CA at `$HOME/cloudswift-test.crt`. Do not commit these local files. Rebuild with the test project settings before running.

```powershell
docker run --rm --name cloudswift-test -p 127.0.0.1:10000:10000 --env-file "$HOME/cloudswift-test.env" --mount "type=bind,source=$HOME/cloudswift-test.crt,target=/app/prod-ca-2021.crt,readonly" cloudswift-review:setup
```

Open http://127.0.0.1:10000 and check the connection panel. A successful /healthz response verifies the UI process only. Check the [workflow](../docs/WORKFLOW.md) for evidence, scoring, review and persistence tests. Stop the local container with `docker stop cloudswift-test`.

This local image expects an external certificate mount. Do not replace the running hosted image with it unless that runtime requirement is satisfied.

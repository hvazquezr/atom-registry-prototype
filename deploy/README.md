# Hosting the Atom Registry

One small server runs everything with `docker-compose.prod.yml`: Caddy (web app and HTTPS), the API
and Postgres. It needs Docker with Compose, ports 80 and 443 open to everyone, and SSH (22) open only
to whoever maintains it.

1. Copy the code to the server, e.g. `git archive HEAD | ssh SERVER 'mkdir -p app && tar x -C app'`.
2. Create `.env` next to `docker-compose.prod.yml`, readable only by its owner:

   ```
   SITE_ADDRESS=203.0.113.10     # the server's fixed IP address, or a domain name that points to it
   POSTGRES_PASSWORD=...         # long, random, letters and digits only
   ```
3. Start it: `docker compose -f docker-compose.prod.yml up -d --build`. Migrations run on start.
4. First time only, with an empty database: create the built-in fields and the first users. This prints
   their password unless `ATOM_SEED_PASSWORD` is set. Change it after signing in.

   ```
   docker compose -f docker-compose.prod.yml exec api python -m app.cli seed
   ```
5. Refresh fields that use `today()` every day from cron:
   `docker compose -f docker-compose.prod.yml exec -T api python -m app.cli refresh-time-dependent`.

**Updates:** repeat steps 1 and 3. **HTTPS:** Caddy gets and renews the Let's Encrypt certificate
itself. With an IP address the certificate lasts about six days, so ports 80 and 443 must stay open.
To move to a domain name, point it at the server, change `SITE_ADDRESS` and run step 3 again.

**Locked out?** `echo 'a-new-password' | docker compose -f docker-compose.prod.yml exec -T api python -m app.cli set-password admin`

# Installable app and public deployment

SmartCampus One uses one web build for Windows and Android. On Windows, open the app in Edge or Chrome and select **Install** from the address bar or browser menu. On Android, open the same HTTPS URL in Chrome and select **Install app** or **Add to Home screen**. The app opens in its own window. It requires a connection to load campus data, and camera attendance requires a secure origin.

## Local install check

Start the backend as shown in the local setup guide. From the frontend directory, build and preview the app.

~~~powershell
npm run build
npm run preview -- --host 127.0.0.1
~~~

Open http://127.0.0.1:4173. Localhost is a secure context for browser testing. For Android, use the public HTTPS URL for the installed app and camera access.

## Production host

The production Compose file expects a Docker host, an HTTPS hostname pointing to the host, and inbound TCP ports 80 and 443. Caddy terminates HTTPS. Nginx serves the app and proxies API calls on the same origin. PostgreSQL and attendance files use persistent volumes. The API and database have no public port bindings.

Set these through the host environment or an ignored .env.production file.

| Variable | Value |
| --- | --- |
| SMARTCAMPUS_DOMAIN | Hostname without a scheme |
| SMARTCAMPUS_DB_PASSWORD | Unique PostgreSQL password |
| SMARTCAMPUS_DATABASE_URL | postgresql+psycopg://smartcampus:PASSWORD@postgres:5432/smartcampus with the URL-encoded password |
| SMARTCAMPUS_SECRET_KEY | Independently generated secret of at least 32 characters |

On the production host, start the stack and create the first administrator.

~~~sh
docker compose --env-file .env.production -f docker-compose.production.yml up --build -d
docker compose --env-file .env.production -f docker-compose.production.yml exec backend python -m scripts.create_super_admin admin@example.edu --name "Platform Administrator"
~~~

After DNS and HTTPS are active, verify the app URL and /api/health, sign in as the platform administrator, and provision the first college and its administrator.

## Same Wi-Fi without internet

Build the frontend once and keep PostgreSQL running on the host PC. Find the host's Wi-Fi IPv4 address with ipconfig. From the backend directory, start the LAN server.

~~~powershell
.\.venv\Scripts\python.exe -m scripts.serve_lan --host 192.168.31.187
~~~

Replace the address with the host's Wi-Fi address. The server prints the HTTPS URL and a public CA certificate path. Transfer only smartcampus-lan-ca.crt to your own client devices and trust it as a CA before opening the HTTPS URL. The browser can then use the camera and install the app. Remove the CA from a client when it no longer uses this LAN server. Sign in again after restarting the LAN server.

The host PC must stay on. If another device cannot connect, check Wi-Fi client isolation and have the host administrator allow inbound TCP 8443 on Wi-Fi from the local subnet. Devices on other networks need an internet connection and a public HTTPS deployment.

# Local setup

Start PostgreSQL and copy the root .env.example to .env for a new installation. Set DATABASE_URL to the local PostgreSQL database. Keep an existing .env if it already points to the intended database.

From the backend directory on Windows, run the following commands.

~~~powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m scripts.create_super_admin admin@example.edu --name "Platform Administrator"
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload
~~~

The administrator command prompts for a password. The API documentation is served at http://127.0.0.1:8000/docs.

In a second terminal, run these commands from the frontend directory.

~~~powershell
npm ci
npm run dev
~~~

Open http://localhost:5173 and sign in as the platform administrator. Create a college under **Colleges**, provision its first administrator under **College admins**, then sign in with that college account. Set up a department, course, section, subject, and room before adding teacher and student accounts. Assign the teacher to a subject and section before scheduling a period.

For local Docker use, run **docker compose up --build** from the project root and open http://127.0.0.1:8080. Compose starts PostgreSQL, applies migrations, starts the API and serves the frontend through Nginx. PostgreSQL and attendance photos use named volumes. To create the first platform administrator inside the running stack, use **docker compose exec backend python -m scripts.create_super_admin admin@example.edu --name "Platform Administrator"**.

The Compose defaults are for local use. A public deployment needs a selected host, HTTPS, a production database and persistent attendance storage, and host-managed secrets. Set APP_ENV=production and provide a dedicated DATABASE_URL and SECRET_KEY through the host's secret settings. Use the ERP provider's API specification to map ERP identifiers, authentication, and sync direction before enabling an external integration.

For verification, run python -m pytest from the backend directory against a migrated PostgreSQL test database and npm run build from the frontend directory.

To fill a weekly schedule, open **Timetable → Generate weekly timetable** as a college administrator. Choose the section, target lessons per subject, daily time window, lesson length and final weekday (1 for Monday through 7 for Sunday). The generator counts existing active periods toward the target and checks teacher and room bookings, section overlaps, room capacity, and lab requirements. Every generated period is saved together. If the request cannot be scheduled, nothing is added. Existing periods remain editable through the timetable screen.

# AI-Powered Career Recommendation System

A Flask web application that helps users assess career readiness, explore technology roles, receive personalised career recommendations, and analyse PDF resumes for skill gaps.

## Features

- Secure user registration, login, logout, password reset, and email OTP verification
- Career-readiness assessment and dashboard
- Role explorer with detailed role information
- Personalised career recommendations
- PDF resume upload and skill-gap analysis
- Machine-learning readiness prediction using scikit-learn
- SQLite-backed local data storage
- Login-protection controls, including account lockouts and OTP expiry limits

## Technology Stack

- **Backend:** Python, Flask, Werkzeug
- **Database:** SQLite
- **Machine learning:** scikit-learn, pandas, NumPy
- **Frontend:** HTML, CSS, JavaScript
- **Document processing:** PyPDF2

## Run Locally

### 1. Clone the repository

```bash
git clone https://github.com/swamigummadilli-ship-it/AI-Powered-Career-Recommendation-System.git
cd AI-Powered-Career-Recommendation-System
```

### 2. Create and activate a virtual environment

```bash
python -m venv .venv
```

On Windows PowerShell:

```powershell
.\.venv\Scripts\Activate.ps1
```

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

### 4. Configure environment variables

Create a `.env` file in the project root. Do not commit this file.

```env
SECRET_KEY=replace-with-a-long-random-secret
MAIL_SERVER=smtp.gmail.com
MAIL_PORT=587
MAIL_USE_TLS=True
MAIL_USERNAME=your-email@example.com
MAIL_PASSWORD=your-email-app-password
MAIL_DEFAULT_SENDER=your-email@example.com
```

Email credentials are optional for local testing; when they are not set, the application uses a mock mail client and prints OTP messages to the terminal.

### 5. Start the application

```bash
python app.py
```

Open `http://127.0.0.1:5000` in your browser.

## Project Structure

```text
app.py             Flask application and routes
auth.py            Authentication, password, and OTP helpers
config.py          Environment-based configuration
database.py        SQLite database setup and access helpers
ml_engine.py       Readiness-prediction model logic
recommend.py       Career recommendation logic
templates/         HTML pages
static/            CSS and JavaScript assets
tests/             Automated tests
```

## Security and Data Notes

- Keep `.env`, `instance/`, and uploaded resumes out of version control.
- Use a strong, unique `SECRET_KEY` in every deployed environment.
- Use an email provider's app password rather than your primary email password.
- The current SQLite database and local file uploads are suitable for development. A production deployment should use managed persistent storage and a hosted database.

## Deployment

This project is prepared for source control on GitHub. For cloud hosting, Vercel is the preferred next option for this Flask application. Before production deployment, configure environment variables in the hosting dashboard and move SQLite/uploads to persistent managed services.

## License

Add a license that matches how you want others to use this project.

# Social Media Studio

A production-quality social media campaign management API built with FastAPI, SQLAlchemy, and Python 3.12. 
It supports multi-platform publishing (Instagram, X), AI-powered caption generation, image variant processing, and secure webhook status callbacks.

## Features

- **Campaign Management**: Full CRUD for campaigns targeting multiple platforms.
- **AI Content Generation**: Generates platform-specific captions automatically using Gemini (or OpenAI) via prompt templates.
- **Image Pipeline**: Uses Pillow to process source images into platform-specific variants (e.g. 1080x1080 for Instagram, 1600x900 for X) with an optional brand watermark.
- **Multi-Platform Publishing**: Clean Architecture adapters for interacting with external platforms. Includes rate-limit handling, exponential backoff with jitter, and idempotency guarantees.
- **Background Scheduler**: Uses APScheduler to poll for due campaigns and execute them asynchronously.
- **Security**: 
  - OAuth tokens are encrypted at rest using AES-GCM (Fernet).
  - Incoming platform webhooks are verified using HMAC-SHA256 signatures in constant time.
- **Observability**: Structured logging with `request_id`, `campaign_id`, `job_id`, and `platform` context variables automatically injected into every log line via `contextvars`.
- **Testing**: 40+ unit and integration tests using `pytest` and `respx` for mock HTTP responses.

## Architecture

![Architecture](https://upload.wikimedia.org/wikipedia/commons/thumb/d/d9/Node.js_logo.svg/1200px-Node.js_logo.svg.png) <!-- Replace with actual architecture diagram if needed -->

The app follows a Clean Architecture approach:
- `app/api/`: FastAPI routers and HTTP validation.
- `app/services/`: Core business logic (AI, Image Processing, Publishing).
- `app/adapters/`: External system integrations (Social Publishers).
- `app/models/`: SQLAlchemy ORM definitions.
- `app/schemas/`: Pydantic validation shapes.
- `app/core/`: Security, logging, and application settings.

## Getting Started

### 1. Requirements
- Python 3.12+
- (Optional) Docker

### 2. Installation

Clone the repository and install dependencies:
```bash
pip install -r requirements.txt
```

### 3. Environment Configuration

Create a `.env` file based on the settings config. Example:
```env
# AI
AI_PROVIDER=gemini
GEMINI_API_KEY=your-gemini-api-key

# Security
# Generate via: python -c "import os,base64; print(base64.b64encode(os.urandom(32)).decode())"
ENCRYPTION_KEY=your-base64-32-byte-key
WEBHOOK_SECRET=your-webhook-secret

# Application
DEBUG=True
BRAND_OVERLAY_ENABLED=True
```

### 4. Running the Server

Start the application with Uvicorn:
```bash
uvicorn app.main:app --reload
```

The server will start on `http://127.0.0.1:8000`.
- Swagger UI Documentation: `http://127.0.0.1:8000/docs`
- ReDoc Documentation: `http://127.0.0.1:8000/redoc`

### 5. Running Tests

Run the full pytest suite:
```bash
pytest -v
```

## Usage Flow

1. **Setup Credentials**: POST to `/auth/tokens` to securely store your OAuth tokens.
2. **Create Campaign**: POST to `/campaigns` with a title, body, platforms, and scheduled time. (Ensure you upload an image for platforms like Instagram).
3. **Generation**: The API will use AI to write captions and Pillow to crop/watermark images.
4. **Publish**: The APScheduler will automatically pick up the job at the `scheduled_at` time, dispatch to adapters, and publish.
5. **Webhooks**: The fake external platforms can `POST` to `/webhook/platform-callback` to update the granular publish status.

## Extensibility

- **New AI Providers**: Implement a new provider in `app.services.caption_service` satisfying the `AIProvider` duck-type.
- **New Platforms**: Create a new adapter in `app.adapters` extending `SocialPublisher`, register it in `factory.py`, and update the prompt template in `prompts/social.yaml`. No database schema changes are required due to the normalized `CampaignPlatform` table.

## License
MIT

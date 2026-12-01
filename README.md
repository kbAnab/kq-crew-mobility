# Crew Task Allocation System for Airline Operations using Random Forest: A Case Study of Kenya Airways

## 1.Project Overview

Airline crew allocation involves assigning qualified crew members to flights while considering qualifications, availability, duty-hour limits, rest periods and operational requirements. Flight disruptions, crew shortages and schedule changes make this process increasingly complex.

This project develops an AI-assisted crew task allocation system that uses machine learning to recommend suitable crew members and support airline operational decision-making.

The system is an academic prototype developed using synthetic crew allocation data. It is not an officially deployed Kenya Airways system.

## 2. Key Features

* Firebase authentication and role-based access.
* Separate interfaces for Flight Crew, Crew Controllers, and Managers.
* Crew schedule and availability management.
* AI-based crew recommendations using a Random Forest model.
* Eligibility filtering based on predefined operational constraints.
* Cloud-based data storage using Firebase Firestore.
* REST API integration for machine learning recommendations.

## 3. Technology Stack

| Component | Technology |
| :--- | :--- |
| Mobile application | Android, Kotlin |
| UI | XML, Material Design 3 |
| Authentication | Firebase Authentication |
| Database | Cloud Firestore |
| Backend | Python, FastAPI |
| Machine Learning | Scikit-learn, Random Forest |
| Data Processing | Pandas, NumPy |
| Deployment | Render |
| Version Control | Git, GitHub |

## Backend deployment on Render

The recommendation API is a FastAPI service in `crew-recomendation-model/crew-ml`. The repository-root `Dockerfile` packages that API and the trained model at `crew-recomendation-model/models/crew_recommender.pkl`. Render runs the API; the Android app calls it over HTTPS.

### Before deploying

1. Push the backend source, root `Dockerfile`, and `crew-recomendation-model/models/crew_recommender.pkl` to the GitHub branch you intend to deploy.
2. Check `git status` and confirm no service-account JSON, private key, `.env`, or other secret is staged. Keep Firebase Admin credentials out of Git. The `.dockerignore` excludes files named `serviceAccountKey.json` and `.env`; keep any other credential files outside the repository and Docker build context too.
3. Confirm the model artifact exists at `crew-recomendation-model/models/crew_recommender.pkl`. The Dockerfile copies this file into the image; a missing artifact causes the service to fail at startup.

### Connect or configure the Render service

1. In the Render Dashboard, connect the existing web service to the GitHub repository and deployment branch. If creating a new service, choose **New → Web Service → Git Provider** and select that repository.
2. Configure the service to use the Docker runtime and the repository root as its build context. Leave **Root Directory** blank and use the root `Dockerfile` (`Dockerfile`). The Dockerfile supplies the start command and listens on Render's `$PORT`; no separate build or start command is required.
3. Enable auto-deploy for commits to the selected branch if desired. A push to that branch will rebuild the backend image and deploy it.
4. Set the health check path to `/health` when the setting is available.

### Configure Firebase credentials and permissions

1. In the Firebase project used by the Android app, create or use a Firebase Admin service-account credential. Confirm its `project_id` is `kenyaairways-ca9ba` and note its `client_email`.
2. In the Render service's **Environment → Secret Files**, add the credential JSON as `firebase-admin.json`. Do not paste its contents into a normal environment variable, commit it, or put it in the Android app.
3. Add these Render environment variables:

   | Name | Value |
   | --- | --- |
   | `GOOGLE_APPLICATION_CREDENTIALS` | `/etc/secrets/firebase-admin.json` |
   | `FIREBASE_PROJECT_ID` | `kenyaairways-ca9ba` |

4. In the Firebase/Google Cloud project IAM settings, grant the service account identified by `client_email` the Firestore access required by the API (for example, **Cloud Datastore User**). Enable the Firebase Cloud Messaging API and grant the service account the **Firebase Cloud Messaging API Admin** role if assignment push notifications are required.
5. Save the settings and redeploy the service so it starts with the configured secret and environment.

### Deploy Firestore rules and prepare test accounts

1. Review the repository's `firestore.rules` file. In Firebase Console, open **Firestore Database → Rules**, replace the rules with the reviewed file contents, and publish them to a test project first. Do not deploy unreviewed rules to production.
2. Register test accounts through the app. Public registration creates a `FLIGHT_CREW` profile. To provision the first test administrator, use Firebase Console to change that test user's `users/{Firebase Auth UID}` document's `role` to `ADMIN`. Keep the UID as the document ID.
3. Optional demo seeding: `crew-recomendation-model/crew-ml/seed_firestore.py` writes sample records to Firestore and can overwrite documents with matching IDs. Run it only against a test project. From `crew-recomendation-model/crew-ml`, first run `python seed_firestore.py --dry-run`; inspect the listed collections and documents, then run `python seed_firestore.py` and confirm the prompt. Provide `--email` only when you want sample duty records attached to an existing test account. The seed script needs local Firebase Admin credentials for the same test project; keep those credentials outside Git.

### Verify the service and connect the Android app

1. After deployment, open `https://<your-render-service>.onrender.com/health`. A healthy response should include `"status": "healthy"`, `"model_loaded": true`, and `"firebase_connected": true`.
2. `firebase_connected: true` confirms the backend can reach Firestore. It does not prove FCM delivery. For pushes, also verify FCM permissions, a registered device installation ID on the user's profile, and a `uid` on the relevant `crew` record that matches the recipient's Firebase Auth UID.
3. Set `recommendation_base_url` in `app/src/main/res/values/strings.xml` to the service's HTTPS base URL, with no endpoint path appended. The current configured value is `https://kenya-airways-2h7p.onrender.com`.
4. Rebuild and install the Android app after changing the URL:

   ```powershell
   .\gradlew.bat :app:assembleDebug
   .\gradlew.bat :app:installDebug
   ```

5. Sign in with a test scheduler account, request recommendations for a test flight, and confirm the API results appear in the app. Request an assignment, approve or reject it as a scheduler, and verify the assignment and notification records in Firestore. Test push receipt separately on a device or emulator with Google Play services and notification permission enabled.

### Redeploy after code changes

Commit and push the intended backend files and updated model artifact to the connected branch. Follow the build in Render's **Events/Deploys** view, then check `/health` and repeat the relevant test workflow. Keep Render environment variables and secret files configured across deployments; never add Firebase Admin credentials to the repository.

### Model limitations

The current recommender is trained on synthetic data. Its metrics are useful for the project demonstration, but they do not establish operational performance. The model only considers the features present in its training data, and its hard-constraint rules do not cover every airline-specific certification or regulatory requirement. Do not use its recommendations for real crew scheduling without authorized operational data, expert review, and validation of all applicable rules.


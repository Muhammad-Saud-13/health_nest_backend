# 03 — Backend Requirements

This file includes only backend-relevant requirements from
`Requirements_v2.docx`. IDs, wording, and priorities are preserved. `M` means
Mandatory and `S` means Should. `OPEN` means the FYP phase is not yet fixed.

## Functional requirements

| ID | Requirement | Priority | Mobile API / Dashboard API / Internal | Phase |
|---|---|---:|---|---|
| FR-1.1 | The system shall authenticate users via email address and password. | M | Mobile API + Dashboard API | FYP-1 |
| FR-1.2 | The system shall provide two user roles: HR/Admin and Employee. | M | Mobile API + Dashboard API | FYP-1 |
| FR-1.3 | The system shall restrict access to features and data according to the user's role. | M | Mobile API + Dashboard API | FYP-1 |
| FR-1.4 | The system shall allow an HR/Admin to create employee accounts by entering Employee ID, name, department, designation and login credentials. | M | Dashboard API; FYP-1 replaced by seed script; schema supports it | FYP-2 |
| FR-1.5 | The system shall allow an HR/Admin to edit, deactivate and delete employee accounts. | M | Dashboard API; FYP-1 replaced by seed script; schema supports it | FYP-2 |
| FR-1.6 | The system shall allow users to log out and shall end the session on logout. | M | Mobile API + Dashboard API | FYP-1 |
| FR-2.1 | The system shall allow an HR/Admin to create, edit and delete departments (e.g. Production, Quality Assurance, Maintenance, Operations, Administration). | M | Dashboard API; FYP-1 replaced by seed script; schema supports it | FYP-2 |
| FR-2.2 | The system shall allow an HR/Admin to assign each employee to a department during registration. | M | Dashboard API; FYP-1 replaced by seed script; schema supports it | FYP-2 |
| FR-2.3 | The system shall allow an HR/Admin to define plants and shifts and assign employees to them. | S | Dashboard API; FYP-1 replaced by seed script; schema supports it | FYP-2 |
| FR-2.4 | The system shall allow an HR/Admin to register a wearable device by its unique identifier. | S | Dashboard API; FYP-1 replaced by seed script; schema supports it | FYP-2 |
| FR-4.2 | The system shall associate received sensor data with the employee currently logged in to the mobile app. | M | Mobile API; backend derives the employee from JWT | FYP-1 |
| FR-4.3 | The system shall transmit the sensor data from the mobile app to the backend server. | M | Mobile API | FYP-1 |
| FR-4.5 | The system shall synchronize locally stored data to the backend when the connection is restored. | S | Mobile API; backend accepts delayed idempotent uploads | FYP-1 |
| FR-4.6 | The system shall buffer 60 seconds of sensor data per employee on the backend for feature extraction. | M | Internal | FYP-1 |
| FR-5.1 | The system shall detect heartbeat peaks in the PPG signal to derive beat-to-beat (RR) intervals. | M | Internal | FYP-1 |
| FR-5.2 | The system shall calculate Mean Heart Rate (HR_mean) and Heart Rate Variability (RMSSD) from each 60-second window. | M | Internal | FYP-1 |
| FR-5.3 | The system shall calculate the Signal Magnitude Area (SMA) from the accelerometer data of each window. | M | Internal | FYP-1 |
| FR-5.4 | The system shall calculate mean skin temperature (TEMP_mean) and its deviation from the employee's baseline (TEMP_delta). | M | Internal | FYP-1 |
| FR-5.5 | The system shall capture the employee's baseline skin temperature during the first five minutes of each shift. | M | Internal | FYP-1 |
| FR-5.6 | The system shall classify each window as Calm or Stressed using the trained Random Forest model. | M | Internal | FYP-1 |
| FR-5.7 | The system shall store each classification result with its timestamp and employee identifier. | M | Internal | FYP-1 |
| FR-5.8 | The system shall use a model trained on the WESAD wrist-device dataset. | M | Internal | FYP-1 |
| FR-6.1 | The system shall evaluate each received SpO2 value independently of the ML model. | S | Internal | FYP-1 |
| FR-6.2 | The system shall generate a critical alert when an employee's SpO2 value falls below 95%. | S | Internal | FYP-1 |
| FR-6.3 | The system shall display the live SpO2 value on the employee's mobile app. | S | Mobile API | FYP-1 |
| FR-6.4 | The system shall display the SpO2 value and an alert badge per employee on the web dashboard. | S | Dashboard API | FYP-1 |
| FR-7.1 | The system shall display the employee's current state (Calm or Stressed) using colour-coded labels and icons. | M | Mobile API; backend returns current state | FYP-1 |
| FR-7.2 | The system shall display the employee’s most recent heart rate, updated at least once per classification window. | M | Mobile API; backend returns most recent heart rate | FYP-1 |
| FR-7.3 | The system shall show an on-screen elevated-stress notice when the employee opens the app and the Stressed probability exceeds a configurable threshold (default 85%), without vibration or push notifications. | M | Mobile API; backend returns probability/alert data and owns threshold configuration | FYP-1 |
| FR-7.6 | The system shall display the employee's own state history for the last 24 hours. | S | Mobile API; backend filters history to JWT user | FYP-1 |
| FR-8.1 | The system shall present a check-in screen to the employee once per shift. | S | Mobile API; backend enforces one `SHIFT_START` check-in per shift | FYP-1 |
| FR-8.2 | The system shall allow the employee to start a check-in on demand. | S | Mobile API; backend accepts `ON_DEMAND` check-ins | FYP-1 |
| FR-8.3 | The system shall collect three tap-based answers: overall feeling (Fine/Tired/Unwell), pain or discomfort (No/Mild/Severe) and stress level (Low/Medium/High). | S | Mobile API; backend validates the three answer domains | FYP-1 |
| FR-8.4 | The system shall store each check-in response with the employee identifier and timestamp. | S | Internal | FYP-1 |
| FR-8.5 | The system shall flag a case for HR review when the ML prediction and the self-reported stress level diverge. | S | Internal | FYP-2 |
| FR-9.1 | The system shall generate an at-risk alert when an employee remains in the Stressed state for a configurable duration. | M | Internal | FYP-1 |
| FR-9.2 | The system shall display a list of at-risk employees on the dashboard home screen. | M | Dashboard API | FYP-2 |
| FR-9.3 | The system shall record each alert with its type, employee, timestamp and status. | M | Internal | FYP-1 |
| FR-9.4 | The system shall allow an HR/Admin to acknowledge or dismiss an alert. | S | Dashboard API | FYP-2 |
| FR-10.1 | The system shall display a list of all employees with their current state and colour-coded status. | M | Dashboard API | FYP-2 |
| FR-10.2 | The system shall display average stress levels per department. | M | Dashboard API | FYP-2 |
| FR-10.3 | The system shall identify and highlight the department with the highest stress level. | M | Dashboard API | FYP-2 |
| FR-10.4 | The system shall provide comparison charts across departments. | M | Dashboard API | FYP-2 |
| FR-10.5 | The system shall display stress trends over time (daily and weekly) per employee and per department. | M | Dashboard API | FYP-2 |
| FR-10.6 | The system shall provide an employee detail view showing profile information, state history and a 24-hour graph. | M | Dashboard API | FYP-2 |
| FR-10.7 | The system shall allow filtering of analytics by department, plant, shift and date range. | S | Dashboard API | FYP-2 |
| FR-10.8 | The system shall display a shift-versus-department heatmap of average stress for the week. | S | Dashboard API | FYP-2 |
| FR-10.9 | The system shall display the team average wellbeing trend for the past seven days. | S | Dashboard API | FYP-2 |
| FR-10.10 | The system shall display the ML prediction and the self-report side by side per employee. | S | Dashboard API | FYP-2 |
| FR-11.1 | The system shall allow an HR/Admin to export a weekly wellbeing report as a PDF. | S | Dashboard API | FYP-2 |
| FR-11.2 | The system shall include an employee state summary table, the shift heatmap and the trend graph in the exported report. | S | Internal | FYP-2 |
| FR-12.1 | The system shall store user, organization, sensor, classification, alert and check-in data in a PostgreSQL database. | M | Internal | FYP-1 |
| FR-12.2 | The system shall allow authorised users to retrieve historical data by employee, department and date range. | M | Mobile API + Dashboard API | OPEN |

## Non-functional requirements

| ID | Requirement | Mobile API / Dashboard API / Internal | Phase |
|---|---|---|---|
| NFR-1.1 | The system shall return a classification result within 5 seconds of receiving a complete 60-second data window. | Internal | FYP-1 |
| NFR-1.2 | The mobile app shall display the elevated-stress notice within 5 seconds of it being generated. | Mobile API | FYP-1 |
| NFR-1.3 | The system shall respond to 95% of API requests within 2 seconds under normal load. | Mobile API + Dashboard API | OPEN |
| NFR-1.4 | The web dashboard shall load each page within 3 seconds on a standard broadband connection. | Dashboard API | FYP-2 |
| NFR-2.2 | The mobile app shall retain locally stored data for at least one 8-hour shift when offline, with no loss on later synchronization. | Mobile API | FYP-1 |
| NFR-2.3 | The backend shall remain available at least 95% of the time during testing and demonstration. | Internal | FYP-1 |
| NFR-2.4 | The system shall not crash when the wearable sends malformed or incomplete data; it shall discard the invalid packet and continue. | Mobile API + Internal | FYP-1 |
| NFR-3.1 | The classification model shall achieve at least 75% accuracy (or an equivalent F1 score) under Leave-One-Subject-Out evaluation on the WESAD dataset. | Internal | FYP-1 |
| NFR-3.2 | The system shall extract the same features in live prediction as those used in model training. | Internal | FYP-1 |
| NFR-5.1 | The system shall transmit all data between the app, dashboard and backend over HTTPS/TLS. | Mobile API + Dashboard API | FYP-1 |
| NFR-5.2 | The system shall store passwords only in hashed form. | Internal | FYP-1 |
| NFR-5.3 | The system shall enforce role-based access control on every API endpoint. | Mobile API + Dashboard API | FYP-1 |
| NFR-5.4 | The system shall expire user sessions after a period of inactivity. | Mobile API + Dashboard API | FYP-1 |
| NFR-5.5 | The system shall protect against common web vulnerabilities such as SQL injection through parameterized queries and input validation. | Mobile API + Dashboard API | FYP-1 |
| NFR-6.1 | The system shall make an employee's individual data accessible only to that employee and to authorised HR/Admin users. | Mobile API + Dashboard API | FYP-1 |
| NFR-6.2 | The system shall use aggregated data for department- and shift-level analytics. | Dashboard API | FYP-2 |
| NFR-6.3 | The system shall not present its output as a medical diagnosis. | Mobile API + Dashboard API | FYP-1 |
| NFR-8.1 | The system shall support at least 50 employees streaming data concurrently within a single organization. | Mobile API + Internal | OPEN |
| NFR-9.2 | The backend shall expose a documented REST API. | Mobile API + Dashboard API | FYP-1 |

**Source for all requirements in this file:** `Requirements_v2.docx`.

## Scope note

Requirements concerning BLE connection behavior, mobile presentation, and
dashboard presentation are included only where they impose a backend API,
storage, authorization, processing, or performance obligation. BLE and Flutter
implementation details are intentionally excluded.


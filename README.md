# Expense Manager Pro

Built this project to practice full-stack development with Flask and manage my own spending habits. It's a complete expense tracking application that supports multiple users, recurring expenses, and data visualization.

Everything is stored in a MySQL database, and I used Bootstrap 5 to make the UI look actively good (including a dark mode because I code at night).

## Key Features
*   **Recurring Expenses**: Set up rent or Netflix once, and the app automatically logs it when it's due.
*   **Visualizations**: Charts show exactly where your money is going.
*   **Budget Alerts**: Sets a monthly limit and warns you if you're burning through cash too fast.
*   **Export Data**: You can download everything as a PDF or Excel file if you want to crunch numbers offline.
*   **Secure**: Uses proper password hashing and session management.

## Setup
If you want to run this locally:

1.  **Install dependencies**:
    ```bash
    pip install -r requirements.txt
    ```

2.  **Database Config**:
    Create a `.env` file in the main folder with your MySQL details. It should look something like this:
    ```ini
    DB_HOST=localhost
    DB_USER=root
    DB_PASSWORD=your_password
    DB_NAME=expense_tracker_db
    SECRET_KEY=some_random_secret_string
    ```

3.  **Run it**:
    ```bash
    python app.py
    ```
    The app will create the database tables automatically for you on the first run.

4.  **Open browser**:
    Go to `http://127.0.0.1:5000`

## Tech Stack
*   **Backend**: Python (Flask)
*   **Database**: MySQL (SQLAlchemy ORM)
*   **Frontend**: HTML, CSS, Bootstrap 5, Chart.js

Feel free to look through the code if you're learning Flask!

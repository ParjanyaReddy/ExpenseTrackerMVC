"""app.py - Controller Layer (MVC)"""

import os
from datetime import datetime, date, timedelta
from typing import Tuple
from urllib.parse import quote_plus
from sqlalchemy import func

from flask import Flask, render_template, request, redirect, url_for, flash, send_file
from werkzeug.wrappers import Response
from dotenv import load_dotenv
from flask_login import LoginManager, login_user, logout_user, login_required, current_user

load_dotenv()

from models import db, Expense, User, Income, Budget, RecurringExpense, EXPENSE_CATEGORIES


def create_app() -> Flask:
    """Create and configure Flask application."""
    app = Flask(__name__)
    
    # Database configuration from environment variables
    db_user = os.getenv('DB_USER', 'root')
    db_password = quote_plus(os.getenv('DB_PASSWORD', ''))
    db_host = os.getenv('DB_HOST', 'localhost')
    db_name = os.getenv('DB_NAME', 'expense_tracker_db')
    
    app.config['SQLALCHEMY_DATABASE_URI'] = f'mysql+pymysql://{db_user}:{db_password}@{db_host}/{db_name}'
    app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
    app.config['SECRET_KEY'] = os.getenv('SECRET_KEY', 'dev-secret-key')
    
    db.init_app(app)
    
    # Setup Flask-Login
    login_manager = LoginManager()
    login_manager.login_view = 'login'
    login_manager.init_app(app)
    
    @login_manager.user_loader
    def load_user(user_id):
        return User.query.get(int(user_id))
        
    return app


app = create_app()


def initialize_database() -> bool:
    """Initialize database and create tables."""
    try:
        with app.app_context():
            # In a real production app, use Flask-Migrate. 
            # For this dev changes, we might need to recreate if schema changed drastically without migration.
            db.create_all()
            return True
    except Exception as e:
        print(f"Database Error: {e}")
        return False


def check_recurring_expenses(user_id: int):
    """Check and generate recurring expenses due for today or past."""
    try:
        today = date.today()
        # Find active recurring expenses that are due
        recurring = RecurringExpense.query.filter(
            RecurringExpense.user_id == user_id, 
            RecurringExpense.is_active == True,
            RecurringExpense.next_due_date <= today
        ).all()
        
        for item in recurring:
            # Create the expense
            new_expense = Expense(
                amount=item.amount,
                category=item.category,
                user_id=user_id,
                date=today, # Expense happens today (or could use next_due_date)
                description=f"{item.description} (Recurring)"
            )
            db.session.add(new_expense)
            
            # Update next due date
            if item.frequency == 'weekly':
                item.next_due_date += timedelta(weeks=1)
            elif item.frequency == 'monthly':
                # Primitive monthly addition
                month = item.next_due_date.month + 1
                year = item.next_due_date.year
                if month > 12:
                    month = 1
                    year += 1
                # Handle varying days in month (simplification: clamp to 28 or use today's day)
                try:
                    item.next_due_date = item.next_due_date.replace(year=year, month=month)
                except ValueError:
                     # If day is 31 and next month has 30, fallback to last day of next month?
                     # Simple approach: skip to 1st of next-next or just +30 days.
                     # Better approach for MVP: +30 days
                     item.next_due_date += timedelta(days=30)
            elif item.frequency == 'yearly':
                item.next_due_date = item.next_due_date.replace(year=item.next_due_date.year + 1)
                
            db.session.commit()
            flash(f'Recurring expense generated: {item.description}', 'info')
            
    except Exception as e:
        print(f"Error checking recurring: {e}")
        db.session.rollback()


# ==============================================================================
# AUTH ROUTES
# ==============================================================================

@app.route('/register', methods=['GET', 'POST'])
def register():
    if current_user.is_authenticated:
        return redirect(url_for('index'))
        
    if request.method == 'POST':
        username = request.form.get('username')
        email = request.form.get('email')
        password = request.form.get('password')
        
        if User.query.filter_by(username=username).first():
            flash('Username already exists', 'danger')
            return redirect(url_for('register'))
            
        if User.query.filter_by(email=email).first():
            flash('Email already registered', 'danger')
            return redirect(url_for('register'))
            
        user = User(username=username, email=email)
        user.set_password(password)
        db.session.add(user)
        db.session.commit()
        
        flash('Registration successful! Please login.', 'success')
        return redirect(url_for('login'))
        
    return render_template('auth/register.html')


@app.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        return redirect(url_for('index'))
        
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        user = User.query.filter_by(username=username).first()
        
        if user and user.check_password(password):
            login_user(user)
            check_recurring_expenses(user.id)
            flash(f'Welcome back, {user.username}!', 'success')
            next_page = request.args.get('next')
            return redirect(next_page or url_for('index'))
        else:
            flash('Invalid username or password', 'danger')
            
    return render_template('auth/login.html')


@app.route('/logout')
@login_required
def logout():
    logout_user()
    flash('You have been logged out.', 'info')
    return redirect(url_for('login'))


# ==============================================================================
# MAIN ROUTES
# ==============================================================================

@app.route('/', methods=['GET'])
@login_required
def index() -> str:
    """Home page - display filtered expenses and statistics."""
    today = date.today()
    
    # Get Filter Parameters
    start_date_str = request.args.get('start_date')
    end_date_str = request.args.get('end_date')
    search_query = request.args.get('search', '').strip()
    category_filter = request.args.get('category')
    
    # Parse dates
    start_date = datetime.strptime(start_date_str, '%Y-%m-%d').date() if start_date_str else None
    end_date = datetime.strptime(end_date_str, '%Y-%m-%d').date() if end_date_str else None
    
    # Get Filtered Expenses for Current User
    expenses = Expense.get_filtered_expenses(
        user_id=current_user.id,
        start_date=start_date,
        end_date=end_date,
        search_query=search_query,
        category=category_filter
    )
    
    # Financial Stats (Current Month for Cards context)
    monthly_expenses = Expense.get_monthly_total(current_user.id, today.year, today.month)
    monthly_income = Income.get_monthly_income(current_user.id, today.year, today.month)
    current_balance = monthly_income - monthly_expenses
    
    # All Count & Total
    total_transactions = len(expenses)
    all_time_total = db.session.query(func.sum(Expense.amount)).filter(Expense.user_id == current_user.id).scalar() or 0.0
    
    # Charts Data Prep
    filtered_total = sum(exp.amount for exp in expenses)
    user_budget = Budget.get_budget(current_user.id, today.month, today.year)
    
    # Category Breakdown
    category_totals = {}
    for exp in expenses:
        category_totals[exp.category] = category_totals.get(exp.category, 0) + exp.amount
    
    category_summary = sorted(category_totals.items(), key=lambda x: x[1], reverse=True)
    
    # Daily Trend
    daily_totals = {}
    for exp in expenses:
        d_str = exp.date.strftime('%Y-%m-%d')
        daily_totals[d_str] = daily_totals.get(d_str, 0) + exp.amount
        
    sorted_dates = sorted(daily_totals.keys())
    chart_dates = sorted_dates
    chart_daily_amounts = [daily_totals[d] for d in sorted_dates]

    # Budget Alert System
    # If user hasn't set a budget, default to 0 (no alert logic applied accurately) or some safe default
    # If budget is 0, we can say 'Set a budget'
    budget_percentage = (monthly_expenses / user_budget * 100) if user_budget > 0 else 0
    budget_warning = budget_percentage >= 90
    budget_exceeded = budget_percentage >= 100
    
    return render_template(
        'index.html',
        expenses=expenses,
        monthly_total=monthly_expenses,
        monthly_income=monthly_income,
        current_balance=current_balance,
        category_summary=category_summary,
        grand_total=all_time_total,
        total_transactions=total_transactions,
        month_name=today.strftime('%B %Y'),
        categories=EXPENSE_CATEGORIES,
        today=today.isoformat(),
        # Filter State
        search_query=search_query,
        start_date=start_date_str,
        end_date=end_date_str,
        current_category=category_filter,
        # Budget alert data
        monthly_budget=user_budget,
        budget_percentage=budget_percentage,
        budget_warning=budget_warning,
        budget_exceeded=budget_exceeded,
        # Chart Data
        chart_labels=list(category_totals.keys()),
        chart_data=list(category_totals.values()),
        chart_dates=chart_dates,
        chart_daily_amounts=chart_daily_amounts
    )


@app.route('/edit/<int:id>', methods=['POST'])
@login_required
def edit_expense(id: int) -> Response:
    """Edit an existing expense."""
    try:
        expense = Expense.get_expense_by_id(id)
        if not expense or expense.user_id != current_user.id:
            flash('Expense not found or access denied!', 'warning')
            return redirect(url_for('index'))
            
        amount_str = request.form.get('amount', '').strip()
        category = request.form.get('category', '').strip()
        date_str = request.form.get('date', '').strip()
        description = request.form.get('description', '').strip()
        
        if amount_str:
            try:
                amount = float(amount_str)
                if amount <= 0:
                    flash('Amount must be positive!', 'danger')
                    return redirect(url_for('index'))
                expense.amount = amount
            except ValueError:
                flash('Invalid amount!', 'danger')
                return redirect(url_for('index'))
                
        if category:
            expense.category = category
        if date_str:
            expense.date = datetime.strptime(date_str, '%Y-%m-%d').date()
        expense.description = description
        
        db.session.commit()
        flash('Expense updated successfully!', 'success')
        
    except Exception as e:
        db.session.rollback()
        flash(f'Error updating expense: {e}', 'danger')
        
    return redirect(url_for('index'))


@app.route('/add', methods=['POST'])
@login_required
def add_expense() -> Response:
    """Add a new expense."""
    try:
        amount_str = request.form.get('amount', '').strip()
        category = request.form.get('category', '').strip()
        date_str = request.form.get('date', '').strip()
        description = request.form.get('description', '').strip() or None
        
        if not amount_str or not category:
            flash('Amount and Category are required!', 'danger')
            return redirect(url_for('index'))
            
        try:
            amount = float(amount_str)
            if amount <= 0: raise ValueError
        except ValueError:
            flash('Invalid amount!', 'danger')
            return redirect(url_for('index'))
            
        expense_date = datetime.strptime(date_str, '%Y-%m-%d').date() if date_str else date.today()
        
        new_expense = Expense(
            amount=amount, 
            category=category, 
            user_id=current_user.id, 
            date=expense_date, 
            description=description
        )
        db.session.add(new_expense)
        db.session.commit()
        flash(f'Expense of ₹{amount:.2f} added!', 'success')
        
    except Exception as e:
        db.session.rollback()
        flash(f'Error: {e}', 'danger')
    
    return redirect(url_for('index'))


@app.route('/delete/<int:id>', methods=['POST'])
@login_required
def delete_expense(id: int) -> Response:
    """Delete an expense by ID."""
    try:
        expense = Expense.get_expense_by_id(id)
        if not expense or expense.user_id != current_user.id:
            flash('Expense not found or access denied!', 'warning')
            return redirect(url_for('index'))
        
        db.session.delete(expense)
        db.session.commit()
        flash('Expense deleted!', 'info')
        
    except Exception as e:
        db.session.rollback()
        flash(f'Error: {e}', 'danger')
    
    return redirect(url_for('index'))


@app.route('/income/add', methods=['POST'])
@login_required
def add_income() -> Response:
    """Add a new income source."""
    try:
        amount = float(request.form.get('amount', 0))
        source = request.form.get('source', '').strip()
        date_str = request.form.get('date', '')
        
        if amount <= 0 or not source:
             flash('Valid amount and source required!', 'danger')
             return redirect(url_for('index'))
             
        inc_date = datetime.strptime(date_str, '%Y-%m-%d').date() if date_str else date.today()
        
        new_income = Income(
            user_id=current_user.id,
            amount=amount,
            source=source,
            date=inc_date
        )
        db.session.add(new_income)
        db.session.commit()
        flash(f'Income of ₹{amount:.2f} added!', 'success')
        
    except Exception as e:
        db.session.rollback()
        flash(f'Error adding income: {e}', 'danger')
        
    return redirect(url_for('index'))


@app.route('/budget/set', methods=['POST'])
@login_required
def set_budget() -> Response:
    """Set monthly budget."""
    try:
        amount = float(request.form.get('amount', 0))
        if amount < 0:
            flash('Budget cannot be negative', 'danger')
            return redirect(url_for('index'))
            
        today = date.today()
        # In a real app, user might want to set budget for future months, 
        # but for now we set it for the current month context.
        Budget.set_budget(current_user.id, today.month, today.year, amount)
        flash(f'Monthly budget set to ₹{amount:.2f}', 'success')
        
    except Exception as e:
        db.session.rollback()
        flash(f'Error setting budget: {e}', 'danger')
        
    return redirect(url_for('index'))


@app.route('/export/<format_type>', methods=['GET'])
@login_required
def export_data(format_type):
    """Export expenses in CSV, Excel, or PDF format."""
    expenses = Expense.get_user_expenses(current_user.id)
    today = date.today().isoformat()
    
    if format_type == 'csv':
        import csv
        import io
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(['ID', 'Date', 'Category', 'Amount (INR)', 'Description'])
        for exp in expenses:
            writer.writerow([exp.id, exp.date, exp.category, exp.amount, exp.description])
        output.seek(0)
        return Response(
            output.getvalue(),
            mimetype="text/csv",
            headers={"Content-disposition": f"attachment; filename=expenses_{today}.csv"}
        )
        
    elif format_type == 'excel':
        import pandas as pd
        import io
        data = [{
            'Date': exp.date,
            'Category': exp.category,
            'Amount': exp.amount,
            'Description': exp.description
        } for exp in expenses]
        
        df = pd.DataFrame(data)
        output = io.BytesIO()
        with pd.ExcelWriter(output, engine='openpyxl') as writer:
            df.to_excel(writer, index=False, sheet_name='Expenses')
        output.seek(0)
        
        return Response(
            output.getvalue(),
            mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-disposition": f"attachment; filename=expenses_{today}.xlsx"}
        )
        
    elif format_type == 'pdf':
        from xhtml2pdf import pisa
        import io
        
        # Calculate total for PDF
        total_amount = sum(exp.amount for exp in expenses)
        
        html_content = render_template('export_pdf.html', expenses=expenses, total=total_amount, date=today, user=current_user)
        output = io.BytesIO()
        pisa_status = pisa.CreatePDF(html_content, dest=output)
        
        if pisa_status.err:
            return "Error generating PDF", 500
            
        output.seek(0)
        return Response(
            output.getvalue(),
            mimetype="application/pdf",
            headers={"Content-disposition": f"attachment; filename=expenses_{today}.pdf"}
        )
    
    return redirect(url_for('index'))


@app.route('/recurring', methods=['GET', 'POST'])
@login_required
def manage_recurring():
    """Manage recurring expenses."""
    if request.method == 'POST':
        try:
            amount = float(request.form.get('amount', 0))
            category = request.form.get('category').strip()
            description = request.form.get('description', '').strip()
            frequency = request.form.get('frequency', 'monthly')
            start_date_str = request.form.get('date')
            
            if amount <= 0 or not category:
                flash('Invalid amount or category', 'danger')
            else:
                start_date = datetime.strptime(start_date_str, '%Y-%m-%d').date() if start_date_str else date.today()
                
                new_recur = RecurringExpense(
                    user_id=current_user.id,
                    amount=amount,
                    category=category,
                    description=description,
                    frequency=frequency,
                    start_date=start_date,
                    next_due_date=start_date # Starts due on this date
                )
                db.session.add(new_recur)
                db.session.commit()
                flash('Recurring expense set!', 'success')
                
        except Exception as e:
            db.session.rollback()
            flash(f'Error: {e}', 'danger')
            

    items = RecurringExpense.query.filter_by(user_id=current_user.id, is_active=True).all()
    # Check for recurring expenses that need to be generated upon visiting the page or login
    check_recurring_expenses(current_user.id)
    return render_template('recurring.html', recurring_items=items, categories=EXPENSE_CATEGORIES, now=date.today())


@app.route('/edit_recurring/<int:id>', methods=['POST'])
@login_required
def edit_recurring(id: int) -> Response:
    """Edit an existing recurring expense."""
    try:
        recur = RecurringExpense.query.get(id)
        if not recur or recur.user_id != current_user.id:
            flash('Recurring expense not found or access denied!', 'warning')
            return redirect(url_for('manage_recurring'))
            
        amount_str = request.form.get('amount', '').strip()
        category = request.form.get('category', '').strip()
        frequency = request.form.get('frequency', '').strip()
        date_str = request.form.get('date', '').strip()
        description = request.form.get('description', '').strip()
        
        if amount_str:
            try:
                amount = float(amount_str)
                if amount <= 0:
                    flash('Amount must be positive!', 'danger')
                    return redirect(url_for('manage_recurring'))
                recur.amount = amount
            except ValueError:
                flash('Invalid amount!', 'danger')
                return redirect(url_for('manage_recurring'))
                
        if category:
            recur.category = category
        if frequency:
            recur.frequency = frequency
        if date_str:
            # Updating next_due_date effectively reschedules it
            recur.next_due_date = datetime.strptime(date_str, '%Y-%m-%d').date()
            
        recur.description = description
        
        db.session.commit()
        flash('Recurring expense updated successfully!', 'success')
        
    except Exception as e:
        db.session.rollback()
        flash(f'Error updating recurring expense: {e}', 'danger')
        
    return redirect(url_for('manage_recurring'))


@app.route('/recurring/delete/<int:id>', methods=['POST'])
@login_required
def delete_recurring(id):
    """Delete a recurring expense."""
    try:
        item = RecurringExpense.query.get(id)
        if item and item.user_id == current_user.id:
            db.session.delete(item)
            db.session.commit()
            flash('Recurring expense removed.', 'info')
        else:
            flash('Item not found.', 'warning')
    except Exception as e:
        db.session.rollback()
        flash(f'Error: {e}', 'danger')
    return redirect(url_for('manage_recurring'))


@app.errorhandler(404)
def page_not_found(error) -> Tuple[str, int]:
    return render_template('404.html'), 404


@app.errorhandler(500)
def internal_server_error(error) -> Tuple[str, int]:
    db.session.rollback()
    return "500 Internal Server Error", 500


if __name__ == '__main__':
    with app.app_context():
        # Force create tables to ensure new schema (User/Income/Budget) exists
        # WARNING: This might fail if tables exist with different schema in MySQL
        # We rely on user permission to "Reset" or we catch error manually if we had a migration tool.
        # Simple hack: If table exists, we assume it matches or we fail hard. 
        # Given we changed schema significantly (added user_id), existing queries would fail anyway.
        # Ideally we drop all.
        try:
           db.create_all()
        except:
           pass 
           
    app.run(host='127.0.0.1', port=5000, debug=True)

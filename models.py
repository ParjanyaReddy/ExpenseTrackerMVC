"""models.py - Model Layer (MVC)"""

from datetime import date, datetime
from typing import List, Optional, Tuple
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import func, extract
from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash

db = SQLAlchemy()


class User(UserMixin, db.Model):
    """User model for authentication."""
    __tablename__ = 'user'
    
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(256), nullable=False)
    
    # Relationships
    expenses = db.relationship('Expense', backref='user', lazy=True)
    incomes = db.relationship('Income', backref='user', lazy=True)
    budgets = db.relationship('Budget', backref='user', lazy=True)
    recurring_expenses = db.relationship('RecurringExpense', backref='user', lazy=True)
    
    def set_password(self, password):
        self.password_hash = generate_password_hash(password)
        
    def check_password(self, password):
        return check_password_hash(self.password_hash, password)


class Budget(db.Model):
    """Monthly Budget model."""
    __tablename__ = 'budget'
    
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    month = db.Column(db.Integer, nullable=False)
    year = db.Column(db.Integer, nullable=False)
    amount = db.Column(db.Float, nullable=False, default=0.0)
    
    @classmethod
    def get_budget(cls, user_id: int, month: int, year: int) -> float:
        budget = cls.query.filter_by(user_id=user_id, month=month, year=year).first()
        return budget.amount if budget else 0.0
        
    @classmethod
    def set_budget(cls, user_id: int, month: int, year: int, amount: float):
        budget = cls.query.filter_by(user_id=user_id, month=month, year=year).first()
        if budget:
            budget.amount = amount
        else:
            budget = cls(user_id=user_id, month=month, year=year, amount=amount)
            db.session.add(budget)
        db.session.commit()



class RecurringExpense(db.Model):
    """Model for recurring expenses."""
    __tablename__ = 'recurring_expense'
    
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    amount = db.Column(db.Float, nullable=False)
    category = db.Column(db.String(100), nullable=False)
    description = db.Column(db.String(255))
    frequency = db.Column(db.String(20), nullable=False)  # 'monthly', 'weekly', 'yearly'
    start_date = db.Column(db.Date, nullable=False)
    next_due_date = db.Column(db.Date, nullable=False)
    is_active = db.Column(db.Boolean, default=True)
    
    def __repr__(self):
        return f'<RecurringExpense {self.description} - {self.amount}>'

class Income(db.Model):
    """Income model for tracking earnings."""
    __tablename__ = 'income'
    
    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    amount = db.Column(db.Float, nullable=False)
    source = db.Column(db.String(100), nullable=False)
    date = db.Column(db.Date, nullable=False, default=date.today)
    description = db.Column(db.String(500), nullable=True)
    
    @classmethod
    def get_monthly_income(cls, user_id: int, year: int, month: int) -> float:
        result = db.session.query(func.sum(cls.amount)).filter(
            cls.user_id == user_id,
            extract('year', cls.date) == year,
            extract('month', cls.date) == month
        ).scalar()
        return result or 0.0


class Expense(db.Model):
    """Expense model for database operations."""
    
    __tablename__ = 'expense'
    
    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    amount = db.Column(db.Float, nullable=False)
    category = db.Column(db.String(100), nullable=False)
    date = db.Column(db.Date, nullable=False, default=date.today)
    description = db.Column(db.String(500), nullable=True)
    
    def __init__(self, amount: float, category: str, user_id: int, date: Optional[date] = None, description: Optional[str] = None):
        self.amount = amount
        self.category = category
        self.user_id = user_id
        self.date = date or datetime.today().date()
        self.description = description
    
    def __repr__(self) -> str:
        return f"<Expense(id={self.id}, amount={self.amount}, category='{self.category}')>"
    
    @classmethod
    def get_user_expenses(cls, user_id: int) -> List['Expense']:
        """Get all expenses for a specific user ordered by date."""
        return cls.query.filter_by(user_id=user_id).order_by(cls.date.desc()).all()
    
    @classmethod
    def get_expense_by_id(cls, expense_id: int) -> Optional['Expense']:
        """Get expense by ID."""
        return cls.query.get(expense_id)

    @classmethod
    def get_filtered_expenses(cls, user_id: int, start_date: Optional[date] = None, 
                            end_date: Optional[date] = None, 
                            search_query: Optional[str] = None,
                            category: Optional[str] = None) -> List['Expense']:
        """Get expenses based on filters for a specific user."""
        query = cls.query.filter_by(user_id=user_id)

        if start_date:
            query = query.filter(cls.date >= start_date)
        if end_date:
            query = query.filter(cls.date <= end_date)
        if category:
            query = query.filter(cls.category == category)
        if search_query:
            search = f"%{search_query}%"
            query = query.filter(
                (cls.description.ilike(search)) | 
                (cls.category.ilike(search))
            )
        
        return query.order_by(cls.date.desc()).all()
    
    @staticmethod
    def get_summary_by_category(user_id: int) -> List[Tuple[str, float]]:
        """Get expense totals aggregated by category for a user."""
        return db.session.query(
            Expense.category,
            func.sum(Expense.amount).label('total')
        ).filter(Expense.user_id == user_id).group_by(Expense.category).order_by(func.sum(Expense.amount).desc()).all()
    
    @staticmethod
    def get_monthly_total(user_id: int, year: int, month: int) -> float:
        """Get total expenses for a specific month for a user."""
        result = db.session.query(func.sum(Expense.amount)).filter(
            Expense.user_id == user_id,
            extract('year', Expense.date) == year,
            extract('month', Expense.date) == month
        ).scalar()
        return result or 0.0


EXPENSE_CATEGORIES: List[str] = [
    'Food & Dining',
    'Transportation',
    'Shopping',
    'Entertainment',
    'Bills & Utilities',
    'Health & Fitness',
    'Education',
    'Travel',
    'Personal Care',
    'Groceries',
    'Housing & Rent',
    'Insurance',
    'Investments',
    'Gifts & Donations',
    'Other'
]

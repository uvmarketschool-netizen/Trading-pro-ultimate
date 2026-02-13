"""
TradingPro Ultimate - Enterprise Edition
PostgreSQL + Redis + Advanced Features
Production-Ready, High-Performance Trading Platform
"""

from flask import Flask, render_template, request, jsonify, session, redirect, url_for, send_file, flash
from flask_mail import Message
from werkzeug.security import generate_password_hash, check_password_hash
from functools import wraps
from datetime import datetime, timedelta
import os
import secrets
import io
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas
from reportlab.lib import colors
from reportlab.platypus import Table, TableStyle
from reportlab.lib.units import inch

# Import configuration and extensions
from config import config
from extensions import db, migrate, mail, cache, limiter, init_extensions
from models import User, Recommendation, Subscription, Invoice, Notification, Chat, Setting, ActivityLog

def create_app(config_name=None):
    """Application factory"""
    if config_name is None:
        config_name = os.environ.get('FLASK_ENV', 'development')
    
    app = Flask(__name__)
    app.config.from_object(config[config_name])
    
    # Initialize extensions
    init_extensions(app)
    
    # Create upload folders
    os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
    os.makedirs(os.path.join(app.config['UPLOAD_FOLDER'], 'charts'), exist_ok=True)
    os.makedirs(os.path.join(app.config['UPLOAD_FOLDER'], 'logos'), exist_ok=True)
    
    # Security headers
    @app.after_request
    def set_security_headers(response):
        for header, value in app.config['SECURITY_HEADERS'].items():
            response.headers[header] = value
        return response
    
    return app

# Create app instance
app = create_app()

# Decorators
def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user_id' not in session:
            flash('Please login to continue', 'error')
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated_function

def admin_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user_id' not in session:
            return redirect(url_for('login'))
        
        user = User.query.get(session['user_id'])
        if not user or not user.is_admin:
            flash('Access denied. Admin privileges required.', 'error')
            return redirect(url_for('dashboard'))
        
        return f(*args, **kwargs)
    return decorated_function

# Helper Functions
def log_activity(action, details=None):
    """Log user activity"""
    if 'user_id' in session:
        log = ActivityLog(
            user_id=session['user_id'],
            action=action,
            details=details,
            ip_address=request.remote_addr,
            user_agent=request.headers.get('User-Agent')
        )
        db.session.add(log)
        db.session.commit()

def send_email(to, subject, body):
    """Send email notification"""
    try:
        msg = Message(subject, recipients=[to])
        msg.body = body
        msg.html = f"<html><body>{body}</body></html>"
        mail.send(msg)
        return True
    except Exception as e:
        app.logger.error(f"Email error: {e}")
        return False

def create_notification(user_id, title, message, notification_type='info'):
    """Create in-app notification"""
    notification = Notification(
        user_id=user_id,
        title=title,
        message=message,
        type=notification_type
    )
    db.session.add(notification)
    db.session.commit()

def get_setting(key, default=None):
    """Get setting value"""
    setting = Setting.query.filter_by(key=key).first()
    return setting.value if setting else default

def set_setting(key, value):
    """Set setting value"""
    setting = Setting.query.filter_by(key=key).first()
    if setting:
        setting.value = value
        setting.updated_at = datetime.utcnow()
    else:
        setting = Setting(key=key, value=value)
        db.session.add(setting)
    db.session.commit()

def generate_invoice_pdf(invoice):
    """Generate PDF invoice with disclaimers"""
    buffer = io.BytesIO()
    c = canvas.Canvas(buffer, pagesize=letter)
    width, height = letter
    
    # Company info
    company_name = get_setting('company_name', 'TradingPro')
    company_email = get_setting('company_email', 'info@tradingpro.com')
    company_phone = get_setting('company_phone', '+91 9876543210')
    company_address = get_setting('company_address', 'Mumbai, India')
    gst_number = get_setting('gst_number', '')
    
    # Header
    c.setFont("Helvetica-Bold", 24)
    c.drawString(1*inch, height - 1*inch, company_name)
    
    c.setFont("Helvetica", 10)
    c.drawString(1*inch, height - 1.3*inch, company_address)
    c.drawString(1*inch, height - 1.5*inch, f"Email: {company_email}")
    c.drawString(1*inch, height - 1.7*inch, f"Phone: {company_phone}")
    if gst_number:
        c.drawString(1*inch, height - 1.9*inch, f"GST: {gst_number}")
    
    # Invoice details
    c.setFont("Helvetica-Bold", 18)
    c.drawString(1*inch, height - 2.5*inch, "INVOICE")
    
    c.setFont("Helvetica", 10)
    c.drawString(1*inch, height - 2.8*inch, f"Invoice #: {invoice.invoice_number}")
    c.drawString(1*inch, height - 3*inch, f"Date: {invoice.created_at.strftime('%Y-%m-%d')}")
    c.drawString(1*inch, height - 3.2*inch, f"Customer: {invoice.user.name}")
    c.drawString(1*inch, height - 3.4*inch, f"Email: {invoice.user.email}")
    
    # Items table
    data = [
        ['Description', 'Amount'],
        [invoice.description or 'Subscription', f"₹{invoice.amount}"],
        ['', ''],
        ['Total', f"₹{invoice.amount}"]
    ]
    
    table = Table(data, colWidths=[4*inch, 2*inch])
    table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), colors.grey),
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('FONTSIZE', (0, 0), (-1, 0), 12),
        ('BOTTOMPADDING', (0, 0), (-1, 0), 12),
        ('GRID', (0, 0), (-1, -1), 1, colors.black),
        ('FONTNAME', (0, -1), (-1, -1), 'Helvetica-Bold'),
    ]))
    
    table.wrapOn(c, width, height)
    table.drawOn(c, 1*inch, height - 5*inch)
    
    # Comprehensive Disclaimer
    c.setFont("Helvetica-Bold", 9)
    c.drawString(1*inch, 1.8*inch, "DISCLAIMER:")
    
    c.setFont("Helvetica", 8)
    disclaimer_lines = [
        "1. FOR EDUCATIONAL PURPOSES ONLY - All trading recommendations are for educational purposes.",
        "2. NOT FINANCIAL ADVICE - This is not financial, investment, or trading advice.",
        "3. CONSULT YOUR ADVISOR - Please consult a certified financial advisor before investing.",
        "4. RISK WARNING - Trading in financial markets involves substantial risk of loss.",
        "5. NO GUARANTEES - Past performance is not indicative of future results.",
        "6. YOUR RESPONSIBILITY - You are solely responsible for your investment decisions."
    ]
    
    y_position = 1.6*inch
    for line in disclaimer_lines:
        c.drawString(1*inch, y_position, line)
        y_position -= 0.15*inch
    
    c.save()
    buffer.seek(0)
    return buffer

# Continue in next part...

# Routes - Landing & Authentication
@app.route('/')
def index():
    """Landing page with disclaimer"""
    if 'user_id' in session:
        return redirect(url_for('dashboard'))
    return render_template('index.html')

@app.route('/register', methods=['GET', 'POST'])
@limiter.limit("5 per hour")
def register():
    """User registration"""
    if request.method == 'POST':
        data = request.json
        
        user = User(
            email=data['email'],
            name=data['name'],
            phone=data.get('phone', '')
        )
        user.set_password(data['password'])
        
        db.session.add(user)
        db.session.commit()
        
        # Send welcome email
        send_email(user.email, 'Welcome to TradingPro!', 
                  f'Hi {user.name}, Welcome to TradingPro!')
        
        log_activity('user_registered', f'New user: {user.email}')
        
        return jsonify({'success': True})
    
    return render_template('register.html')

@app.route('/login', methods=['GET', 'POST'])
@limiter.limit("10 per hour")
def login():
    """User login"""
    if request.method == 'POST':
        data = request.json
        user = User.query.filter_by(email=data['email']).first()
        
        if user and user.check_password(data['password']):
            session['user_id'] = user.id
            session['is_admin'] = user.is_admin
            user.last_login = datetime.utcnow()
            db.session.commit()
            
            log_activity('user_login', f'User logged in: {user.email}')
            
            return jsonify({'success': True, 'redirect': url_for('dashboard')})
        
        return jsonify({'success': False, 'message': 'Invalid credentials'})
    
    return render_template('login.html')

@app.route('/logout')
def logout():
    """User logout"""
    log_activity('user_logout')
    session.clear()
    return redirect(url_for('index'))

@app.route('/dashboard')
@login_required
def dashboard():
    """Main dashboard router"""
    user = User.query.get(session['user_id'])
    if user.is_admin:
        return redirect(url_for('admin_dashboard'))
    return redirect(url_for('customer_dashboard'))

# Admin Routes
@app.route('/admin/dashboard')
@admin_required
def admin_dashboard():
    """Admin dashboard"""
    stats = {
        'total_users': User.query.filter_by(is_admin=False).count(),
        'paid_users': User.query.filter_by(subscription_status='paid').count(),
        'free_users': User.query.filter_by(subscription_status='free').count(),
        'total_recommendations': Recommendation.query.count(),
        'active_recommendations': Recommendation.query.filter_by(status='active').count(),
        'revenue': db.session.query(db.func.sum(Subscription.amount)).scalar() or 0
    }
    return render_template('admin_dashboard.html', stats=stats)

# Customer Routes
@app.route('/customer/dashboard')
@login_required
def customer_dashboard():
    """Customer dashboard"""
    user = User.query.get(session['user_id'])
    return render_template('customer_dashboard.html', user=user)

@app.route('/analytics')
@login_required
def analytics():
    """Analytics dashboard"""
    user = User.query.get(session['user_id'])
    return render_template('analytics.html', user=user)

# API Routes
@app.route('/api/recommendations', methods=['GET'])
@cache.cached(timeout=300, query_string=True)
def get_recommendations():
    """Get recommendations with caching"""
    query = Recommendation.query
    
    if request.args.get('status'):
        query = query.filter_by(status=request.args.get('status'))
    if request.args.get('type'):
        query = query.filter_by(type=request.args.get('type'))
    
    recommendations = query.order_by(Recommendation.created_at.desc()).all()
    return jsonify([r.to_dict() for r in recommendations])

@app.route('/api/analytics/calculate', methods=['POST'])
@login_required
def calculate_analytics():
    """Calculate profit/loss analytics"""
    data = request.json
    capital = float(data.get('capital', 100000))
    allocation_percent = float(data.get('allocation_percent', 10))
    
    recommendations = Recommendation.query.filter_by(status='closed').all()
    
    # Calculate profits (simplified version)
    total_profit = 0
    total_trades = len(recommendations)
    
    for rec in recommendations:
        if rec.actual_exit_price and rec.entry_price:
            quantity = (capital * allocation_percent / 100) / rec.entry_price
            profit = (rec.actual_exit_price - rec.entry_price) * quantity
            total_profit += profit
    
    return jsonify({
        'total_trades': total_trades,
        'net_profit': round(total_profit, 2),
        'roi': round((total_profit / capital * 100), 2) if capital > 0 else 0
    })

# Database initialization
@app.cli.command()
def init_db():
    """Initialize database"""
    db.create_all()
    
    # Create default admin
    admin = User.query.filter_by(email='admin@tradingpro.com').first()
    if not admin:
        admin = User(
            email='admin@tradingpro.com',
            name='Administrator',
            is_admin=True
        )
        admin.set_password('admin@123')
        db.session.add(admin)
        db.session.commit()
    
    print("✅ Database initialized!")

if __name__ == '__main__':
    with app.app_context():
        db.create_all()
    app.run(debug=True, host='0.0.0.0', port=5000)

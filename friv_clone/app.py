import os
from datetime import datetime
from functools import wraps

from dotenv import load_dotenv
from flask import Flask, render_template, request, redirect, url_for, session, flash, jsonify
from flask_sqlalchemy import SQLAlchemy
from werkzeug.security import generate_password_hash, check_password_hash


load_dotenv()

basedir = os.path.abspath(os.path.dirname(__file__))
instance_dir = os.path.join(basedir, "instance")
os.makedirs(instance_dir, exist_ok=True)

app = Flask(__name__)
app.config["SECRET_KEY"] = os.getenv("SECRET_KEY", "troque-esta-chave-no-.env")
app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///" + os.path.join(instance_dir, "database.db")
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

db = SQLAlchemy(app)

class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password = db.Column(db.String(255), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    scores = db.relationship("Score", backref="user", lazy=True, cascade="all, delete-orphan")
    reviews = db.relationship("Review", backref="user", lazy=True, cascade="all, delete-orphan")


class Game(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(120), nullable=False)
    description = db.Column(db.Text, nullable=True)
    category = db.Column(db.String(50), nullable=False)
    thumbnail_url = db.Column(db.String(300), nullable=True)
    # 'canvas' -> jogo nativo em JS/Canvas embutido no game.html
    # 'iframe' -> jogo externo carregado via <iframe src="code_or_url">
    game_type = db.Column(db.String(20), nullable=False, default="canvas")
    code_or_url = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    scores = db.relationship("Score", backref="game", lazy=True, cascade="all, delete-orphan")
    reviews = db.relationship("Review", backref="game", lazy=True, cascade="all, delete-orphan")


class Score(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    game_id = db.Column(db.Integer, db.ForeignKey("game.id"), nullable=False)
    score_value = db.Column(db.Integer, nullable=False, default=0)
    date = db.Column(db.DateTime, default=datetime.utcnow)


class Review(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    game_id = db.Column(db.Integer, db.ForeignKey("game.id"), nullable=False)
    rating = db.Column(db.Integer, nullable=False, default=5)  # 1 a 5 estrelas
    comment = db.Column(db.String(500), nullable=True)
    date = db.Column(db.DateTime, default=datetime.utcnow)


def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if "user_id" not in session:
            flash("Você precisa estar logado para acessar essa página.", "error")
            return redirect(url_for("login"))
        return f(*args, **kwargs)
    return decorated


@app.context_processor
def inject_globals():
    current_user = None
    if "user_id" in session:
        current_user = User.query.get(session["user_id"])
    return dict(current_user=current_user, current_year=datetime.utcnow().year)


@app.route("/")
def index():
    games = Game.query.order_by(Game.created_at.desc()).all()
    categories = ["Ação", "Raciocínio", "Arcade", "Esportes"]
    return render_template("index.html", games=games, categories=categories)


@app.route("/game/<int:game_id>")
def game(game_id):
    g = Game.query.get_or_404(game_id)

    best_score = 0
    if "user_id" in session:
        best = (
            Score.query.filter_by(user_id=session["user_id"], game_id=game_id)
            .order_by(Score.score_value.desc())
            .first()
        )
        best_score = best.score_value if best else 0

    top_scores = (
        db.session.query(Score, User)
        .join(User, User.id == Score.user_id)
        .filter(Score.game_id == game_id)
        .order_by(Score.score_value.desc())
        .limit(5)
        .all()
    )

    reviews = (
        db.session.query(Review, User)
        .join(User, User.id == Review.user_id)
        .filter(Review.game_id == game_id)
        .order_by(Review.date.desc())
        .limit(10)
        .all()
    )

    avg_rating = db.session.query(db.func.avg(Review.rating)).filter_by(game_id=game_id).scalar()
    avg_rating = round(avg_rating, 1) if avg_rating else 0

    return render_template(
        "game.html",
        game=g,
        best_score=best_score,
        top_scores=top_scores,
        reviews=reviews,
        avg_rating=avg_rating,
        review_count=len(reviews),
    )


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")

        if not username or not email or not password:
            flash("Preencha todos os campos.", "error")
            return redirect(url_for("register"))

        if password != confirm_password:
            flash("As senhas não coincidem.", "error")
            return redirect(url_for("register"))

        if len(password) < 4:
            flash("A senha deve ter pelo menos 4 caracteres.", "error")
            return redirect(url_for("register"))

        if User.query.filter_by(username=username).first():
            flash("Esse nome de usuário já está em uso.", "error")
            return redirect(url_for("register"))

        if User.query.filter_by(email=email).first():
            flash("Esse e-mail já está cadastrado.", "error")
            return redirect(url_for("register"))

        hashed_password = generate_password_hash(password)
        new_user = User(username=username, email=email, password=hashed_password)
        db.session.add(new_user)
        db.session.commit()

        flash("Cadastro realizado com sucesso! Faça login para continuar.", "success")
        return redirect(url_for("login"))

    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")

        user = User.query.filter_by(username=username).first()
        if user and check_password_hash(user.password, password):
            session["user_id"] = user.id
            flash(f"Bem-vindo de volta, {user.username}!", "success")
            return redirect(url_for("index"))

        flash("Usuário ou senha inválidos.", "error")
        return redirect(url_for("login"))

    return render_template("login.html")


@app.route("/logout")
def logout():
    session.pop("user_id", None)
    flash("Você saiu da sua conta.", "success")
    return redirect(url_for("index"))


@app.route("/profile")
@login_required
def profile():
    user = User.query.get(session["user_id"])

    best_per_game = (
        db.session.query(Game.id, Game.title, Game.category, db.func.max(Score.score_value).label("best"))
        .join(Score, Score.game_id == Game.id)
        .filter(Score.user_id == user.id)
        .group_by(Game.id)
        .order_by(db.func.max(Score.score_value).desc())
        .all()
    )

    total_plays = Score.query.filter_by(user_id=user.id).count()

    return render_template(
        "profile.html",
        user=user,
        best_per_game=best_per_game,
        total_plays=total_plays,
    )


@app.route("/add_game", methods=["GET", "POST"])
def add_game():
    if request.method == "POST":
        title = request.form.get("title", "").strip()
        description = request.form.get("description", "").strip()
        category = request.form.get("category", "Arcade")
        thumbnail_url = request.form.get("thumbnail_url", "").strip()
        game_type = request.form.get("game_type", "canvas")
        code_or_url = request.form.get("code_or_url", "").strip()

        if not title:
            flash("O título do jogo é obrigatório.", "error")
            return redirect(url_for("add_game"))

        if not thumbnail_url:
            thumbnail_url = "https://placehold.co/400x260/1f2333/8b5cf6?text=" + title.replace(" ", "+")

        new_game = Game(
            title=title,
            description=description,
            category=category,
            thumbnail_url=thumbnail_url,
            game_type=game_type,
            code_or_url=code_or_url,
        )
        db.session.add(new_game)
        db.session.commit()

        flash("Jogo cadastrado com sucesso!", "success")
        return redirect(url_for("index"))

    return render_template("add_game.html")


@app.route("/api/score", methods=["POST"])
def api_save_score():
    if "user_id" not in session:
        return jsonify({"ok": False, "message": "Você precisa estar logado."}), 401

    data = request.get_json(silent=True) or {}
    game_id = data.get("game_id")
    try:
        score_value = int(data.get("score_value", 0))
    except (TypeError, ValueError):
        score_value = 0

    g = Game.query.get(game_id)
    if not g:
        return jsonify({"ok": False, "message": "Jogo não encontrado."}), 404

    new_score = Score(user_id=session["user_id"], game_id=game_id, score_value=score_value)
    db.session.add(new_score)
    db.session.commit()

    best = (
        Score.query.filter_by(user_id=session["user_id"], game_id=game_id)
        .order_by(Score.score_value.desc())
        .first()
    )
    return jsonify({"ok": True, "best_score": best.score_value, "is_new_record": best.score_value == score_value})


@app.route("/game/<int:game_id>/review", methods=["POST"])
@login_required
def add_review(game_id):
    Game.query.get_or_404(game_id)
    try:
        rating = int(request.form.get("rating", 5))
    except (TypeError, ValueError):
        rating = 5
    rating = max(1, min(5, rating))
    comment = request.form.get("comment", "").strip()[:500]

    review = Review(user_id=session["user_id"], game_id=game_id, rating=rating, comment=comment)
    db.session.add(review)
    db.session.commit()

    flash("Avaliação enviada, obrigado!", "success")
    return redirect(url_for("game", game_id=game_id))


def seed_data():
    if Game.query.count() > 0:
        return

    games = [
        Game(
            title="Jogo da Cobrinha",
            description="O clássico Snake! Use as setas do teclado para comer as maçãs e crescer sem bater nas paredes ou no próprio corpo.",
            category="Arcade",
            thumbnail_url="https://placehold.co/400x260/16a34a/ffffff?text=Snake",
            game_type="canvas",
            code_or_url="snake",
        ),
        Game(
            title="Pong Retrô",
            description="O lendário jogo de tênis de mesa em pixels. Rebata a bola com o mouse ou as setas e não deixe ela passar!",
            category="Esportes",
            thumbnail_url="https://placehold.co/400x260/2563eb/ffffff?text=Pong",
            game_type="canvas",
            code_or_url="pong",
        ),
        Game(
            title="Flappy Block",
            description="Desvie dos obstáculos e voe o mais longe possível clicando ou pressionando espaço. Simples, viciante e desafiador!",
            category="Ação",
            thumbnail_url="https://placehold.co/400x260/f59e0b/ffffff?text=Flappy",
            game_type="canvas",
            code_or_url="flappy",
        ),
        Game(
            title="Jogo da Memória",
            description="Teste sua memória! Encontre todos os pares de cartas viradas no menor número de tentativas possível.",
            category="Raciocínio",
            thumbnail_url="https://placehold.co/400x260/9333ea/ffffff?text=Memoria",
            game_type="canvas",
            code_or_url="memory",
        ),
    ]
    db.session.bulk_save_objects(games)
    db.session.commit()


with app.app_context():
    db.create_all()
    seed_data()



if __name__ == '__main__':
    app.run(debug=True, host='0.0.0.0', port=5000)

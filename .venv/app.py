from datetime import datetime
from decimal import Decimal, InvalidOperation
from functools import wraps
import base64
import os
import re
from uuid import uuid4

from flask import (
    Flask, flash, make_response, redirect, render_template, request, session, url_for,
)
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import func, inspect, text
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename

app = Flask(__name__)
app.config["SQLALCHEMY_DATABASE_URI"] = os.environ.get(
    "DATABASE_URL", "mysql+pymysql://root@localhost/galeria_desenhos"
)
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
app.secret_key = os.environ.get("SECRET_KEY", "chave-local-de-demonstracao")
app.config["UPLOAD_FOLDER"] = os.path.join(app.static_folder, "imagens")
os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)

db = SQLAlchemy(app)


class Usuario(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    nome = db.Column(db.String(100), nullable=False)
    email = db.Column(db.String(255), nullable=False, unique=True, index=True)
    senha_hash = db.Column(db.String(255), nullable=False)
    criado_em = db.Column(db.DateTime, nullable=False, default=datetime.now)
    is_admin = db.Column(db.Boolean, nullable=False, default=False)


class Desenho(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    titulo = db.Column(db.String(100), nullable=False)
    aluno = db.Column(db.String(100), nullable=False)
    imagem = db.Column(db.String(255))
    criado_em = db.Column(db.DateTime, nullable=False, default=datetime.now)
    usuario_id = db.Column(
        db.Integer, db.ForeignKey("usuario.id", ondelete="SET NULL"), nullable=True, index=True
    )


class Doacao(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    desenho_id = db.Column(
        db.Integer, db.ForeignKey("desenho.id", ondelete="CASCADE"), nullable=False, index=True
    )
    valor = db.Column(db.Numeric(10, 2), nullable=False)
    criado_em = db.Column(db.DateTime, nullable=False, default=datetime.now)


def usuario_atual():
    usuario_id = session.get("usuario_id")
    return db.session.get(Usuario, usuario_id) if usuario_id else None


def pode_alterar_desenho(desenho):
    usuario = usuario_atual()
    return bool(usuario and (usuario.is_admin or desenho.usuario_id == usuario.id))


def login_obrigatorio(funcao):
    @wraps(funcao)
    def funcao_protegida(*args, **kwargs):
        if not usuario_atual():
            session.clear()
            flash("Entre ou crie uma conta para continuar.", "warning")
            return redirect(url_for("login"))
        return funcao(*args, **kwargs)
    return funcao_protegida


def migrar_esquema():
    """Acrescenta colunas novas sem apagar os dados já cadastrados."""
    inspetor = inspect(db.engine)
    if inspetor.has_table("usuario"):
        colunas_usuario = {coluna["name"] for coluna in inspetor.get_columns("usuario")}
        if "is_admin" not in colunas_usuario:
            with db.engine.begin() as conexao:
                conexao.execute(text(
                    "ALTER TABLE usuario ADD COLUMN is_admin BOOLEAN NOT NULL DEFAULT 0"
                ))

    inspetor = inspect(db.engine)
    if not inspetor.has_table("desenho"):
        return
    colunas = {coluna["name"] for coluna in inspetor.get_columns("desenho")}
    with db.engine.begin() as conexao:
        if "criado_em" not in colunas:
            conexao.execute(text("ALTER TABLE desenho ADD COLUMN criado_em DATETIME NULL"))
        if "usuario_id" not in colunas:
            conexao.execute(text("ALTER TABLE desenho ADD COLUMN usuario_id INTEGER NULL"))
        conexao.execute(text(
            "UPDATE desenho SET criado_em = CURRENT_TIMESTAMP WHERE criado_em IS NULL"
        ))
    indices = {indice["name"] for indice in inspect(db.engine).get_indexes("desenho")}
    if "ix_desenho_usuario_id" not in indices:
        with db.engine.begin() as conexao:
            conexao.execute(text("CREATE INDEX ix_desenho_usuario_id ON desenho (usuario_id)"))


@app.route("/")
def index():
    if not usuario_atual():
        session.clear()
        return redirect(url_for("login"))

    # Os filtros e a ordenação do catálogo continuam disponíveis após o login.
    ordem = request.args.get("ordem", "nome_asc")
    totais = (
        db.session.query(
            Doacao.desenho_id.label("desenho_id"),
            func.sum(Doacao.valor).label("total_doacoes"),
        )
        .group_by(Doacao.desenho_id)
        .subquery()
    )
    total_doacoes = func.coalesce(totais.c.total_doacoes, 0)
    consulta = db.session.query(
        Desenho, total_doacoes.label("total_doacoes")
    ).outerjoin(totais, totais.c.desenho_id == Desenho.id)

    if ordem == "nome_desc":
        consulta = consulta.order_by(Desenho.titulo.desc())
    elif ordem == "data_recente":
        consulta = consulta.order_by(Desenho.criado_em.desc(), Desenho.id.desc())
    elif ordem == "data_antiga":
        consulta = consulta.order_by(Desenho.criado_em.asc(), Desenho.id.asc())
    elif ordem == "doacoes":
        consulta = consulta.order_by(total_doacoes.desc(), Desenho.titulo.asc())
    else:
        ordem = "nome_asc"
        consulta = consulta.order_by(Desenho.titulo.asc())

    desenhos = consulta.all()
    return render_template("index.html", desenhos=desenhos, ordem=ordem)


@app.route("/cadastro", methods=["GET", "POST"])
def cadastro():
    if request.method == "POST":
        nome = request.form.get("nome", "").strip()
        email = request.form.get("email", "").strip().lower()
        senha = request.form.get("senha", "")
        if not nome or not email or not senha:
            flash("Preencha nome, e-mail e senha.", "danger")
        elif not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
            flash("Informe um e-mail válido.", "danger")
        elif len(senha) < 8:
            flash("A senha precisa ter pelo menos 8 caracteres.", "danger")
        elif Usuario.query.filter(func.lower(Usuario.email) == email).first():
            flash("Já existe uma conta cadastrada com esse e-mail.", "danger")
        else:
            usuario = Usuario(
                nome=nome,
                email=email,
                senha_hash=generate_password_hash(senha),
            )
            db.session.add(usuario)
            db.session.commit()
            session.clear()
            session["usuario_id"] = usuario.id
            session["usuario_nome"] = usuario.nome
            session["usuario_admin"] = bool(usuario.is_admin)
            flash("Conta criada. Você já pode acessar a galeria e publicar desenhos.", "success")
            return redirect(url_for("index"))
    return render_template("cadastro.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        senha = request.form.get("senha", "")
        usuario = Usuario.query.filter(func.lower(Usuario.email) == email).first()
        if usuario and check_password_hash(usuario.senha_hash, senha):
            session.clear()
            session["usuario_id"] = usuario.id
            session["usuario_nome"] = usuario.nome
            session["usuario_admin"] = bool(usuario.is_admin)
            flash(f"Bem-vindo(a), {usuario.nome}!", "success")
            return redirect(url_for("index"))
        flash("E-mail ou senha incorretos.", "danger")
    return render_template("login.html")


@app.route("/sair")
def sair():
    session.clear()
    flash("Você saiu da sua conta.", "success")
    return redirect(url_for("login"))


@app.route("/sobre")
def sobre():
    return render_template("sobre.html")


@app.route("/desenho/<int:id>")
def detalhe_desenho(id):
    desenho = Desenho.query.get_or_404(id)
    total_doacoes = (
        db.session.query(func.sum(Doacao.valor))
        .filter_by(desenho_id=desenho.id)
        .scalar() or Decimal("0.00")
    )
    doacoes_recentes = (
        Doacao.query.filter_by(desenho_id=desenho.id)
        .order_by(Doacao.criado_em.desc(), Doacao.id.desc())
        .limit(10)
        .all()
    )
    return render_template(
        "detalhe.html",
        desenho=desenho,
        total_doacoes=total_doacoes,
        doacoes_recentes=doacoes_recentes,
    )


@app.route("/desenho/<int:id>/doar", methods=["POST"])
def doar(id):
    desenho = Desenho.query.get_or_404(id)
    valor_informado = request.form.get("valor", "").strip().replace(",", ".")
    try:
        valor = Decimal(valor_informado)
        if not valor.is_finite() or valor <= 0:
            raise InvalidOperation
    except (InvalidOperation, ValueError):
        flash("Informe um valor de doação válido e maior que zero.", "danger")
        return redirect(url_for("detalhe_desenho", id=desenho.id))
    db.session.add(Doacao(desenho_id=desenho.id, valor=valor))
    db.session.commit()
    flash(f"Doação demonstrativa de R$ {valor:.2f} registrada para este desenho.", "success")
    return redirect(url_for("detalhe_desenho", id=desenho.id))


@app.route("/desenhar")
@login_obrigatorio
def desenhar():
    return render_template("desenhar.html")


@app.route("/salvar-desenho", methods=["POST"])
@login_obrigatorio
def salvar_desenho():
    usuario = usuario_atual()
    titulo = request.form.get("titulo", "").strip()
    imagem = request.form.get("imagem", "")
    if not titulo or not imagem or "," not in imagem:
        flash("Informe um título e faça o desenho antes de salvar.", "danger")
        return redirect(url_for("desenhar"))
    try:
        dados_imagem = base64.b64decode(imagem.split(",", 1)[1], validate=True)
    except (ValueError, TypeError):
        flash("Não foi possível ler a imagem. Tente desenhar novamente.", "danger")
        return redirect(url_for("desenhar"))
    nome_imagem = f"{uuid4().hex}.png"
    caminho = os.path.join(app.config["UPLOAD_FOLDER"], nome_imagem)
    with open(caminho, "wb") as arquivo:
        arquivo.write(dados_imagem)
    desenho = Desenho(
        titulo=titulo,
        aluno=usuario.nome,
        imagem=nome_imagem,
        usuario_id=usuario.id,
    )
    db.session.add(desenho)
    db.session.commit()
    session["cadastrados_na_sessao"] = session.get("cadastrados_na_sessao", 0) + 1
    flash("Desenho salvo com sucesso!", "success")
    return redirect(url_for("index"))


@app.route("/novo", methods=["GET", "POST"])
@login_obrigatorio
def novo():
    if request.method == "POST":
        usuario = usuario_atual()
        titulo = request.form.get("titulo", "").strip()
        arquivo = request.files.get("imagem")
        if not titulo:
            flash("O título do desenho é obrigatório.", "danger")
            return render_template("novo.html")

        nome_imagem = None
        if arquivo and arquivo.filename:
            nome_original = secure_filename(arquivo.filename)
            if "." not in nome_original:
                flash("O arquivo de imagem precisa ter uma extensão válida.", "danger")
                return render_template("novo.html")
            extensao = nome_original.rsplit(".", 1)[-1].lower()
            if extensao not in {"png", "jpg", "jpeg", "gif", "webp"}:
                flash("Use uma imagem PNG, JPG, GIF ou WEBP.", "danger")
                return render_template("novo.html")
            nome_imagem = f"{uuid4().hex}.{extensao}"
            arquivo.save(os.path.join(app.config["UPLOAD_FOLDER"], nome_imagem))

        desenho = Desenho(
            titulo=titulo,
            aluno=usuario.nome,
            imagem=nome_imagem,
            usuario_id=usuario.id,
        )
        db.session.add(desenho)
        db.session.commit()
        session["cadastrados_na_sessao"] = session.get("cadastrados_na_sessao", 0) + 1
        flash("Desenho cadastrado com sucesso!", "success")
        return redirect(url_for("index"))
    return render_template("novo.html")


def autorizar_alteracao(desenho):
    if not usuario_atual():
        session.clear()
        flash("Entre na sua conta para continuar.", "warning")
        return redirect(url_for("login"))
    if not pode_alterar_desenho(desenho):
        flash("Você só pode alterar desenhos cadastrados por você.", "danger")
        return redirect(url_for("detalhe_desenho", id=desenho.id))
    return None


@app.route("/desenho/<int:id>/editar", methods=["GET", "POST"])
@login_obrigatorio
def editar(id):
    desenho = Desenho.query.get_or_404(id)
    resposta = autorizar_alteracao(desenho)
    if resposta:
        return resposta
    if request.method == "POST":
        titulo = request.form.get("titulo", "").strip()
        aluno = request.form.get("aluno", "").strip()
        if not titulo or not aluno:
            flash("Título e artista são obrigatórios.", "danger")
            return render_template("editar.html", desenho=desenho)
        desenho.titulo = titulo
        desenho.aluno = aluno
        db.session.commit()
        flash("Desenho atualizado com sucesso.", "success")
        return redirect(url_for("detalhe_desenho", id=desenho.id))
    return render_template("editar.html", desenho=desenho)


@app.route("/desenho/<int:id>/excluir", methods=["POST"])
@login_obrigatorio
def excluir(id):
    desenho = Desenho.query.get_or_404(id)
    resposta = autorizar_alteracao(desenho)
    if resposta:
        return resposta
    Doacao.query.filter_by(desenho_id=desenho.id).delete()
    db.session.delete(desenho)
    db.session.commit()
    flash("Desenho excluído com sucesso.", "success")
    return redirect(url_for("index"))


@app.route("/perfil")
@login_obrigatorio
def perfil():
    usuario = usuario_atual()
    cadastrados = session.get("cadastrados_na_sessao", 0)
    return render_template(
        "perfil.html", nome_visitante=usuario.nome, cadastrados=cadastrados
    )


@app.route("/esquecer")
def esquecer():
    resposta = make_response(redirect(url_for("index")))
    resposta.delete_cookie("visitante")
    return resposta


@app.route("/tema")
def tema():
    tema_atual = request.cookies.get("tema", "claro")
    novo_tema = "escuro" if tema_atual == "claro" else "claro"
    resposta = make_response(redirect(request.referrer or url_for("index")))
    resposta.set_cookie("tema", novo_tema, max_age=60 * 60 * 24 * 30)
    return resposta


if __name__ == "__main__":
    with app.app_context():
        db.create_all()
        migrar_esquema()
    app.run(debug=True)

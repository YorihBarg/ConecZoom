from flask import Flask, url_for, redirect, request, render_template, make_response, session, flash
from flask_sqlalchemy import SQLAlchemy
import os
from uuid import uuid4
from werkzeug.utils import secure_filename

app = Flask(__name__)
app.config["SQLALCHEMY_DATABASE_URI"] = (
    "mysql+pymysql://root@localhost/galeria_desenhos"
)
db = SQLAlchemy(app)

app.secret_key = "ser_creto_1324"
app.config["UPLOAD_FOLDER"] = os.path.join(app.static_folder, "imagens")
os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)

@app.route("/")
def index():
    desenhos = Desenho.query.all()
    return render_template("index.html", desenhos=desenhos)

@app.route("/sobre")
def sobre():
    return render_template("sobre.html")

@app.route("/desenho/<int:id>")
def detalhe_desenho(id):
    desenho = Desenho.query.get_or_404(id)
    return render_template("detalhe.html", desenho=desenho)

@app.route("/desenhar")
def desenhar():
    return render_template("desenhar.html")

@app.route("/salvar-desenho", methods=["POST"])
def salvar_desenho():

    titulo = request.form.get("titulo")
    aluno = request.form.get("aluno")
    imagem = request.form.get("imagem")

    if not titulo or not aluno or not imagem:
        flash("Preencha todos os campos.", "danger")
        return redirect(url_for("desenhar"))

    # Remove a parte inicial do formato Base64
    imagem = imagem.split(",")[1]

    import base64

    dados_imagem = base64.b64decode(imagem)

    nome_imagem = f"{uuid4().hex}.png"

    caminho = os.path.join(
        app.config["UPLOAD_FOLDER"],
        nome_imagem
    )

    with open(caminho, "wb") as arquivo:
        arquivo.write(dados_imagem)

    desenho = Desenho(
        titulo=titulo,
        aluno=aluno,
        imagem=nome_imagem
    )

    db.session.add(desenho)
    db.session.commit()

    session["cadastrados_na_sessao"] = session.get(
        "cadastrados_na_sessao", 0
    ) + 1

    flash("Desenho salvo com sucesso!", "success")

    return redirect(url_for("index"))
 
@app.route("/novo", methods=["GET", "POST"])
def novo():
    if request.method == "POST":

        titulo = request.form.get("titulo")
        aluno = request.form.get("aluno")
        arquivo = request.files.get("imagem")

        if not titulo or not aluno:
            flash("Título e aluno são obrigatórios.", "danger")
            return render_template("novo.html")

        nome_imagem = None

        if arquivo and arquivo.filename:

            nome_original = secure_filename(arquivo.filename)

            extensao = nome_original.rsplit(".", 1)[-1].lower()

            nome_imagem = f"{uuid4().hex}.{extensao}"

            caminho = os.path.join(
                app.config["UPLOAD_FOLDER"],
                nome_imagem
            )

            arquivo.save(caminho)

        desenho = Desenho(
            titulo=titulo,
            aluno=aluno,
            imagem=nome_imagem
        )

        db.session.add(desenho)
        db.session.commit()
        session["cadastrados_na_sessao"] = session.get("cadastrados_na_sessao", 0) + 1
        flash("Desenho cadastrado com sucesso!", "success")

        return redirect(url_for("index"))

    return render_template("novo.html")

@app.route("/desenho/<int:id>/editar", methods=["GET", "POST"])
def editar(id):
    desenho = Desenho.query.get_or_404(id)

    if request.method == "POST":
        titulo = request.form.get("titulo")
        aluno = request.form.get("aluno")

        if not titulo or not aluno:
            flash("Título e aluno são obrigatórios.", "danger")
            return render_template("editar.html", desenho=desenho)

        desenho.titulo = titulo
        desenho.aluno = aluno

        db.session.commit()

        flash("Desenho atualizado com sucesso!", "success")

        return redirect(url_for("detalhe_desenho", id=desenho.id))

    return render_template("editar.html", desenho=desenho)

@app.route("/desenho/<int:id>/excluir", methods=["POST"])
def excluir(id):
    desenho = Desenho.query.get_or_404(id)

    db.session.delete(desenho)
    db.session.commit()

    flash("Desenho excluído com sucesso!", "success")

    return redirect(url_for("index"))

@app.route("/perfil")
def perfil():
    nome_visitante = request.cookies.get("visitante")
    cadastrados = session.get("cadastrados_na_sessao", 0)

    if not nome_visitante:
        flash("Visitante não encontrado.")

    return render_template(
        "perfil.html",
        nome_visitante=nome_visitante,
        cadastrados=cadastrados
    )

@app.route("/esquecer")
def esquecer():
    resp = make_response(redirect(url_for("index")))
    resp.delete_cookie("visitante")
    return resp

@app.route("/tema")
def tema():
    tema_atual = request.cookies.get("tema", "claro")

    if tema_atual == "claro":
        novo_tema = "escuro"
    else:
        novo_tema = "claro"

    resp = make_response(redirect(request.referrer or url_for("index")))
    resp.set_cookie("tema", novo_tema, max_age=60 * 60 * 24 * 30)

    return resp

class Desenho(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    titulo = db.Column(db.String(100), nullable=False)
    aluno = db.Column(db.String(100), nullable=False)
    imagem = db.Column(db.String(255))

if __name__ == "__main__":
    with app.app_context():
        db.create_all()
    app.run(debug=True)
    
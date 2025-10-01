from flask import Flask, render_template, request, redirect, url_for, session, flash, g
from pymongo import MongoClient
from bson.objectid import ObjectId

# Importaciones para seguridad y sesiones
from werkzeug.security import generate_password_hash, check_password_hash
from flask_session import Session 

# --- Configuración ---
app = Flask(__name__)

# ⚠️ CLAVE SECRETA: Es esencial para la seguridad de flash y las sesiones
app.config["SECRET_KEY"] = "tu_clave_secreta_aqui_cambiala" 

# Configuración de la sesión
app.config["SESSION_PERMANENT"] = False
app.config["SESSION_TYPE"] = "filesystem"
Session(app)

# Conexión a MongoDB
MONGO_URI = "mongodb://localhost:27017/"
client = MongoClient(MONGO_URI)
# Nombre de base de datos: "directorio"
db = client.directorio 

# --- Lógica Global de Sesión ---

@app.before_request
def load_logged_in_user():
    """Carga el objeto de usuario antes de cada solicitud y lo guarda en g.user."""
    user_id = session.get("user_id")

    if user_id is None:
        g.user = None
    else:
        try:
            # Buscamos el usuario en la base de datos por su ObjectId
            usuario = db.Usuarios.find_one({"_id": ObjectId(user_id)})
            g.user = usuario
        except Exception:
            # Limpiar la sesión si el ID no es válido o el usuario ya no existe
            g.user = None
            session.pop('user_id', None)

# --- Rutas de la Aplicación (Directorio) ---

@app.route('/')
def lista_negocios():
    """Ruta principal: Muestra la lista de negocios, con soporte para búsqueda y filtro."""
    
    # Obtener parámetros de búsqueda y filtro de la URL
    query_busqueda = request.args.get('busqueda')
    query_categoria = request.args.get('categoria')
    
    # 1. Construir el objeto de consulta (filtro) para MongoDB
    filtro_mongo = {}
    
    # Filtro por Categoría
    if query_categoria and query_categoria != 'todos':
        filtro_mongo['id_categoria'] = query_categoria
    
    # Búsqueda por Nombre (usando expresiones regulares para coincidencia parcial e insensible)
    if query_busqueda:
        # $regex: permite buscar coincidencias parciales. $options: 'i' ignora mayúsculas/minúsculas.
        filtro_mongo['nombre'] = {"$regex": query_busqueda, "$options": 'i'}
        
    # 2. Ejecutar la consulta con el filtro
    negocios = list(db.Negocios.find(filtro_mongo))
    
    # 3. Búsqueda de nombre de categoría para mostrar y lista para el menú de filtro
    todas_categorias = list(db.Categorias.find()) 
    
    for negocio in negocios:
        if 'id_categoria' in negocio and negocio['id_categoria']:
            try:
                cat_id = ObjectId(negocio['id_categoria'])
                # Buscar el nombre de la categoría por ID para mostrarlo
                categoria = next((cat for cat in todas_categorias if cat['_id'] == cat_id), None)
                negocio['nombre_categoria'] = categoria['nombre_cat'] if categoria else "N/A"
            except Exception:
                negocio['nombre_categoria'] = "ID Inválido"

    # Pasar todos los datos necesarios a la plantilla
    return render_template('index.html', 
                           negocios=negocios, 
                           categorias=todas_categorias,
                           busqueda_actual=query_busqueda or '',
                           categoria_actual=query_categoria or 'todos')


@app.route('/agregar_negocio', methods=['GET', 'POST'])
def agregar_negocio():
    """Ruta para añadir nuevos negocios."""
    
    # Restricción: Solo usuarios logueados pueden agregar negocios
    if "user_id" not in session:
        flash("Debes iniciar sesión para agregar un negocio.", "danger")
        return redirect(url_for('login'))

    categorias = list(db.Categorias.find())
    
    if request.method == 'POST':
        datos_negocio = {
            "nombre": request.form['nombre_negocio'],
            "descripcion": request.form['descripcion'],
            "telefono": request.form['telefono'],
            "direccion": request.form['direccion'],
            "id_categoria": request.form['id_categoria'],
            "id_creador": session["user_id"] # Guardamos el ID del creador
        }
        
        db.Negocios.insert_one(datos_negocio)
        flash("Negocio agregado con éxito.", "success") 
        return redirect(url_for('lista_negocios'))
    
    return render_template('agregar.html', categorias=categorias)


@app.route('/negocio/<negocio_id>/editar', methods=['GET', 'POST'])
def editar_negocio(negocio_id):
    """Ruta para editar un negocio existente."""
    
    # Restricción 1: Solo usuarios logueados pueden editar
    if "user_id" not in session:
        flash("Debes iniciar sesión para editar un negocio.", "danger")
        return redirect(url_for('login'))

    # Cargar categorías para el menú desplegable
    categorias = list(db.Categorias.find())
    
    # Intentar obtener el negocio
    try:
        negocio = db.Negocios.find_one({"_id": ObjectId(negocio_id)})
        if not negocio:
            return "Negocio no encontrado", 404
    except:
        return "ID de Negocio inválido", 400

    id_creador = negocio.get('id_creador')

    # 🛑 RESTRICCIÓN 2: Comprobar Autoría
    # Permite edición si eres el creador O si el negocio es antiguo (id_creador is None).
    if id_creador and id_creador != session["user_id"]:
        flash("Solo el creador de este negocio puede editarlo.", "danger")
        return redirect(url_for('ver_negocio', negocio_id=negocio_id))
    
    if request.method == 'POST':
        # 1. Preparar los datos actualizados del formulario
        datos_actualizados = {
            "nombre": request.form['nombre_negocio'],
            "descripcion": request.form['descripcion'],
            "telefono": request.form['telefono'],
            "direccion": request.form['direccion'],
            "id_categoria": request.form['id_categoria'] 
        }
        
        # 2. Actualizar el documento en MongoDB
        db.Negocios.update_one(
            {"_id": ObjectId(negocio_id)},
            {"$set": datos_actualizados}
        )
        
        flash("Negocio actualizado con éxito.", "warning")
        
        # 3. Redirigir a la página de detalle
        return redirect(url_for('ver_negocio', negocio_id=negocio_id))
    
    # Método GET: Mostrar el formulario pre-llenado
    return render_template('editar_negocio.html', negocio=negocio, categorias=categorias)


@app.route('/negocio/<negocio_id>/eliminar', methods=['POST'])
def eliminar_negocio(negocio_id):
    """Ruta para eliminar un negocio y sus datos asociados (valoraciones, horarios)."""
    
    # Restricción 1: Solo usuarios logueados pueden eliminar
    if "user_id" not in session:
        flash("Debes iniciar sesión para eliminar un negocio.", "danger")
        return redirect(url_for('login'))

    try:
        # Cargar el negocio para obtener el ID del creador
        negocio = db.Negocios.find_one({"_id": ObjectId(negocio_id)})
        
        if not negocio:
            flash("Negocio no encontrado.", "danger")
            return redirect(url_for('lista_negocios'))
            
        id_creador = negocio.get('id_creador')

        # 🛑 RESTRICCIÓN 2: Comprobar Autoría
        # Solo bloquea si el creador está ASIGNADO y no coincide.
        if id_creador and id_creador != session["user_id"]:
            flash("Solo el creador de este negocio puede eliminarlo.", "danger")
            return redirect(url_for('ver_negocio', negocio_id=negocio_id))

        # 1. Eliminar el negocio
        db.Negocios.delete_one({"_id": ObjectId(negocio_id)})
        
        # 2. (Opcional pero recomendado) Eliminar datos relacionados
        db.Valoraciones.delete_many({"id_negocio": negocio_id})
        db.Horarios.delete_one({"id_negocio": negocio_id})
        
        flash("Negocio y datos asociados eliminados.", "danger")
        # Redirigir al listado principal después de la eliminación
        return redirect(url_for('lista_negocios'))
        
    except:
        flash("Error al eliminar el negocio o ID inválido.", "danger")
        return redirect(url_for('lista_negocios'))


@app.route('/categorias', methods=['GET', 'POST'])
def gestionar_categorias():
    """Ruta para añadir y listar categorías."""
    # Restricción: Solo usuarios logueados pueden gestionar categorías
    if "user_id" not in session:
        flash("Debes iniciar sesión para gestionar categorías.", "danger")
        return redirect(url_for('login'))
        
    if request.method == 'POST':
        nombre_cat = request.form['nombre_cat']
        db.Categorias.insert_one({"nombre_cat": nombre_cat})
        flash("Categoría agregada con éxito.", "success")
        return redirect(url_for('gestionar_categorias'))

    categorias = list(db.Categorias.find())
    
    return render_template('categorias.html', categorias=categorias)


@app.route('/categorias/<cat_id>/editar', methods=['GET', 'POST'])
def editar_categoria(cat_id):
    """Ruta para editar el nombre de una categoría."""
    
    # Restricción: Solo usuarios logueados pueden editar
    if "user_id" not in session:
        flash("Debes iniciar sesión para editar categorías.", "danger")
        return redirect(url_for('login'))

    try:
        categoria = db.Categorias.find_one({"_id": ObjectId(cat_id)})
        if not categoria:
            flash("Categoría no encontrada.", "danger")
            return redirect(url_for('gestionar_categorias'))
    except:
        flash("ID de Categoría inválido.", "danger")
        return redirect(url_for('gestionar_categorias'))

    if request.method == 'POST':
        nuevo_nombre = request.form['nombre_cat']
        
        # 1. Actualizar el documento en MongoDB
        db.Categorias.update_one(
            {"_id": ObjectId(cat_id)},
            {"$set": {"nombre_cat": nuevo_nombre}}
        )
        
        flash(f"Categoría '{categoria['nombre_cat']}' actualizada a '{nuevo_nombre}'.", "warning")
        
        # 2. Redirigir a la lista de gestión de categorías
        return redirect(url_for('gestionar_categorias'))
    
    # Método GET: Mostrar el formulario pre-llenado
    return render_template('editar_categoria.html', categoria=categoria)


@app.route('/categorias/<cat_id>/eliminar', methods=['POST'])
def eliminar_categoria(cat_id):
    """Ruta para eliminar una categoría, con chequeo de dependencias."""
    
    # Restricción: Solo usuarios logueados pueden eliminar
    if "user_id" not in session:
        flash("Debes iniciar sesión para eliminar categorías.", "danger")
        return redirect(url_for('login'))

    # 🛑 Chequeo de dependencia: Verificar si algún negocio la usa
    negocio_existente = db.Negocios.find_one({"id_categoria": cat_id})
    
    if negocio_existente:
        flash("No se puede eliminar la categoría. Primero elimina o reasigna los negocios que la usan.", "danger")
        return redirect(url_for('gestionar_categorias'))
    
    try:
        # 1. Obtener el nombre para el mensaje flash
        categoria = db.Categorias.find_one({"_id": ObjectId(cat_id)})
        nombre_eliminado = categoria['nombre_cat'] if categoria else "Categoría Desconocida"
        
        # 2. Eliminar el documento
        db.Categorias.delete_one({"_id": ObjectId(cat_id)})
        
        flash(f"Categoría '{nombre_eliminado}' eliminada correctamente.", "danger")
        
    except Exception as e:
        flash("Error al eliminar la categoría o ID inválido.", "danger")
        
    return redirect(url_for('gestionar_categorias'))


@app.route('/negocio/<negocio_id>')
def ver_negocio(negocio_id):
    """Ruta de Detalle: Muestra un negocio, sus valoraciones, el promedio y el horario."""
    
    try:
        negocio = db.Negocios.find_one({"_id": ObjectId(negocio_id)})
    except:
        return "Error: Negocio no encontrado o ID inválido", 404

    if not negocio:
        return "Negocio no encontrado", 404

    # --- LÓGICA DE VALORACIONES ---
    valoraciones = list(db.Valoraciones.find({"id_negocio": negocio_id}))
    
    # 🌟 OBTENER NOMBRES DE USUARIO PARA CADA VALORACIÓN
    for val in valoraciones:
        user_id = val['id_usuario']
        try:
            usuario = db.Usuarios.find_one({"_id": ObjectId(user_id)})
            val['nombre_usuario'] = usuario['nombre_usuario'] if usuario else "Usuario Eliminado"
        except:
            val['nombre_usuario'] = "Usuario Desconocido"

    # Cálculo del promedio (existente)
    total_estrellas = sum(v['estrellas'] for v in valoraciones)
    conteo_valoraciones = len(valoraciones)
    
    if conteo_valoraciones > 0:
        promedio = round(total_estrellas / conteo_valoraciones, 1)
    else:
        promedio = "Sin calificación"
    
    # --- LÓGICA DE HORARIOS ---
    horario_existente = db.Horarios.find_one({"id_negocio": negocio_id})
    horarios = horario_existente['horarios'] if horario_existente else {}
    
    return render_template('detalle.html', 
                           negocio=negocio, 
                           valoraciones=valoraciones, 
                           promedio_estrellas=promedio,
                           horarios=horarios,
                           id_creador=negocio.get('id_creador')) # Pasamos el ID del creador


@app.route('/negocio/<negocio_id>/valorar', methods=['GET', 'POST'])
def valorar_negocio(negocio_id):
    """Ruta para ver y enviar una valoración para un negocio específico."""
    
    # Restricción: Solo usuarios logueados pueden valorar
    if "user_id" not in session:
        flash("Debes iniciar sesión para enviar una valoración.", "danger")
        return redirect(url_for('login'))

    try:
        negocio = db.Negocios.find_one({"_id": ObjectId(negocio_id)})
    except:
        return "Error: Negocio no encontrado o ID inválido", 404

    if request.method == 'POST':
        datos_valoracion = {
            "estrellas": int(request.form['estrellas']), 
            "comentario": request.form['comentario'],
            "id_negocio": negocio_id,
            "id_usuario": session["user_id"] # Usamos el ID del usuario logueado
        }
        
        db.Valoraciones.insert_one(datos_valoracion)
        flash("Valoración enviada con éxito.", "success")
        
        return redirect(url_for('ver_negocio', negocio_id=negocio_id))
    
    return render_template('valorar.html', negocio=negocio)


@app.route('/negocio/<negocio_id>/horario', methods=['GET', 'POST'])
def gestionar_horario(negocio_id):
    """Ruta para ver y modificar los horarios de un negocio."""
    
    # Restricción: Solo usuarios logueados pueden modificar horarios
    if "user_id" not in session:
        flash("Debes iniciar sesión para gestionar horarios.", "danger")
        return redirect(url_for('login'))

    dias = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"]
    
    try:
        negocio = db.Negocios.find_one({"_id": ObjectId(negocio_id)})
    except:
        return "Error: Negocio no encontrado o ID inválido", 404

    horario_existente = db.Horarios.find_one({"id_negocio": negocio_id})
    
    if request.method == 'POST':
        datos_horario = {"id_negocio": negocio_id, "horarios": {}}
        
        for dia in dias:
            apertura = request.form.get(f'{dia.lower()}_apertura')
            cierre = request.form.get(f'{dia.lower()}_cierre')
            cerrado = request.form.get(f'{dia.lower()}_cerrado')

            if cerrado:
                datos_horario["horarios"][dia] = "Cerrado"
            elif apertura and cierre:
                datos_horario["horarios"][dia] = f"{apertura} - {cierre}"
            else:
                 datos_horario["horarios"][dia] = "No especificado"

        if horario_existente:
            db.Horarios.update_one(
                {"id_negocio": negocio_id},
                {"$set": datos_horario}
            )
        else:
            db.Horarios.insert_one(datos_horario)

        flash("Horarios actualizados con éxito.", "warning")
        return redirect(url_for('ver_negocio', negocio_id=negocio_id))
    
    horarios_actuales = horario_existente['horarios'] if horario_existente else {}
    
    return render_template('horario.html', 
                           negocio=negocio, 
                           dias=dias, 
                           horarios_actuales=horarios_actuales)


# --- Rutas de Usuarios (Login/Registro) ---

@app.route('/registro', methods=['GET', 'POST'])
def registro():
    """Ruta para registrar nuevos usuarios."""
    if request.method == 'POST':
        nombre = request.form['nombre_usuario']
        correo = request.form['correo']
        password = request.form['password']
        
        if db.Usuarios.find_one({"correo": correo}):
            flash("El correo ya está registrado.", "danger")
            return render_template('registro.html', error="El correo ya está registrado.")
        
        hashed_password = generate_password_hash(password)
        
        db.Usuarios.insert_one({
            "nombre_usuario": nombre,
            "correo": correo,
            "password": hashed_password 
        })
        
        # Iniciar sesión automáticamente
        usuario = db.Usuarios.find_one({"correo": correo})
        session["user_id"] = str(usuario["_id"])
        
        flash(f"¡Bienvenido, {nombre}! Registro exitoso.", "success")
        return redirect(url_for('lista_negocios'))
    
    return render_template('registro.html')

@app.route('/login', methods=['GET', 'POST'])
def login():
    """Ruta para el inicio de sesión."""
    if request.method == 'POST':
        correo = request.form['correo']
        password = request.form['password']
        
        usuario = db.Usuarios.find_one({"correo": correo})
        
        if usuario and check_password_hash(usuario['password'], password):
            session["user_id"] = str(usuario["_id"])
            flash(f"Inicio de sesión exitoso.", "success")
            return redirect(url_for('lista_negocios'))
        else:
            flash("Correo o contraseña incorrectos.", "danger")
            return render_template('login.html', error="Correo o contraseña incorrectos.")

    return render_template('login.html')

@app.route('/logout')
def logout():
    """Ruta para cerrar sesión."""
    session.pop('user_id', None)
    flash("Sesión cerrada correctamente.", "warning")
    return redirect(url_for('lista_negocios'))


# --- Ejecución ---
if __name__ == '__main__':
    app.run(debug=True)
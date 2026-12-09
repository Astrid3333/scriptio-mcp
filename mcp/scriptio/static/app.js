"use strict";

const state = {
  path: "",
  kind: "",
  project: null,
  scene: null,
};

const $ = (id) => document.getElementById(id);

function status(message, kind) {
  const el = $("status");
  el.textContent = message || "";
  el.className = kind || "";
}

async function api(path, options) {
  const response = await fetch(path, options || {});
  let data = {};
  try {
    data = await response.json();
  } catch (err) {
    data = { error: "Respuesta ilegible del servidor." };
  }
  if (!response.ok) {
    throw new Error(data.error || `Error ${response.status}`);
  }
  return data;
}

function post(body) {
  return api("/api/write", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

async function listProjects() {
  const dir = $("dir").value.trim();
  try {
    const data = await api(`/api/projects?dir=${encodeURIComponent(dir)}`);
    const list = $("projects");
    list.innerHTML = "";
    data.projects.forEach((project) => {
      const item = document.createElement("li");
      const button = document.createElement("button");
      button.type = "button";
      button.textContent = project.name;
      button.title = project.path;
      button.onclick = () => {
        $("project").value = project.path;
        openProject(project.path);
      };
      item.appendChild(button);
      list.appendChild(item);
    });
    status(`${data.projects.length} guion(es) en ${data.dir}`);
  } catch (err) {
    status(err.message, "error");
  }
}

async function openProject(path) {
  try {
    const data = await api(`/api/project?path=${encodeURIComponent(path)}`);
    state.path = path;
    state.kind = data.kind;
    state.project = data;
    renderInfo(data);
    renderOutline(data);
    renderEditor(null);
    status(`Abierto: ${data.info.title || data.info.name || path}`);
    await loadTemplates();
  } catch (err) {
    status(err.message, "error");
  }
}

function renderInfo(data) {
  const info = data.info || {};
  const stats = data.stats || {};
  // Los nombres de campo difieren entre formatos (.yw7 guarda "Title" y
  // "AuthorName"; .trelby no tiene portada), asi que se aceptan ambos.
  const rows = [
    ["Tipo", data.kind],
    ["Título", info.Title || info.title || ""],
    ["Autor", info.AuthorName || info.author || ""],
    ["Escenas", stats.scenes ?? stats.scene_count ?? (data.scenes || []).length],
    ["Palabras", stats.words ?? stats.word_count ?? ""],
    ["Capítulos", (data.chapters || []).length],
    ["Personajes", (data.characters || []).length],
  ];
  const box = $("info");
  box.innerHTML = "";
  const table = document.createElement("table");
  rows.forEach(([key, value]) => {
    if (value === "" || value === undefined) return;
    const tr = document.createElement("tr");
    const th = document.createElement("th");
    th.textContent = key;
    const td = document.createElement("td");
    td.textContent = String(value);
    tr.appendChild(th);
    tr.appendChild(td);
    table.appendChild(tr);
  });
  box.appendChild(table);
}

function renderOutline(data) {
  const box = $("outline");
  box.innerHTML = "";
  const chapters = data.chapters || [];
  const scenes = data.scenes || [];

  if (chapters.length) {
    chapters.forEach((chapter) => {
      const wrap = document.createElement("div");
      wrap.className = "chapter";
      const title = document.createElement("h3");
      title.textContent = chapter.title || chapter.id;
      wrap.appendChild(title);
      scenes
        .filter((scene) => scene.chapter_id === chapter.id)
        .forEach((scene) => wrap.appendChild(sceneButton(scene)));
      box.appendChild(wrap);
    });
    const orphans = scenes.filter(
      (scene) => !chapters.some((chapter) => chapter.id === scene.chapter_id)
    );
    if (orphans.length) {
      const wrap = document.createElement("div");
      wrap.className = "chapter";
      const title = document.createElement("h3");
      title.textContent = "Sin capítulo";
      wrap.appendChild(title);
      orphans.forEach((scene) => wrap.appendChild(sceneButton(scene)));
      box.appendChild(wrap);
    }
  } else {
    scenes.forEach((scene) => box.appendChild(sceneButton(scene)));
  }
}

function sceneButton(scene) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "scene";
  const left = document.createElement("span");
  left.textContent = scene.title || "(sin título)";
  const right = document.createElement("span");
  right.className = "st";
  right.textContent = scene.status || scene.id;
  button.appendChild(left);
  button.appendChild(right);
  button.onclick = () => openScene(scene.id);
  return button;
}

async function openScene(sceneId) {
  try {
    const scene = await api(
      `/api/scene?path=${encodeURIComponent(state.path)}&id=${encodeURIComponent(sceneId)}`
    );
    state.scene = scene;
    renderEditor(scene);
    status(`Escena ${sceneId}`);
  } catch (err) {
    status(err.message, "error");
  }
}

function field(label, value, multiline) {
  const wrap = document.createElement("div");
  const tag = document.createElement("label");
  tag.textContent = label;
  const input = document.createElement(multiline ? "textarea" : "input");
  input.value = value || "";
  if (multiline) input.style.minHeight = "90px";
  wrap.appendChild(tag);
  wrap.appendChild(input);
  return { wrap, input };
}

function renderEditor(scene) {
  const box = $("editor");
  box.innerHTML = "";
  if (!scene) {
    const empty = document.createElement("p");
    empty.className = "empty";
    empty.textContent = "Abre un guion y elige una escena.";
    box.appendChild(empty);
    return;
  }
  const meta = scene.metadata || {};

  const title = field("Título", scene.title, false);
  const content = field("Texto de la escena", scene.content, true);
  box.appendChild(title.wrap);
  box.appendChild(content.wrap);

  if (state.kind === "yw7") {
    const statusField = field("Estado", scene.status || "Outline", false);
    const goal = field("Objetivo", meta.goal, false);
    const conflict = field("Conflicto", meta.conflict, false);
    const outcome = field("Desenlace", meta.outcome, false);
    const ratings = document.createElement("div");
    ratings.className = "grid";
    for (let i = 1; i <= 4; i += 1) {
      const rating = field(`Valoración ${i}`, (meta.campos_libres || {})[`Field${i}`], false);
      rating.input.type = "number";
      rating.input.min = "1";
      rating.input.max = "5";
      ratings.appendChild(rating.wrap);
    }
    const tags = field("Etiquetas (separadas por ;)", (meta.tags || []).join(";"), false);
    box.appendChild(statusField.wrap);
    box.appendChild(goal.wrap);
    box.appendChild(conflict.wrap);
    box.appendChild(outcome.wrap);
    box.appendChild(tags.wrap);
    box.appendChild(ratings);

    const actions = document.createElement("div");
    actions.className = "actions";
    const save = document.createElement("button");
    save.type = "button";
    save.textContent = "Guardar escena";
    save.onclick = () =>
      saveScene({
        title: title.input.value,
        content: content.input.value,
        status: statusField.input.value,
        goal: goal.input.value,
        conflict: conflict.input.value,
        outcome: outcome.input.value,
        tags: tags.input.value,
        ratings: ratings,
      });
    const append = document.createElement("button");
    append.type = "button";
    append.textContent = "Añadir texto";
    append.onclick = () => appendScene(content.input.value);
    actions.appendChild(save);
    actions.appendChild(append);
    box.appendChild(actions);
  } else {
    const actions = document.createElement("div");
    actions.className = "actions";
    const save = document.createElement("button");
    save.type = "button";
    save.textContent = "Guardar escena";
    save.onclick = () =>
      saveScene({ title: title.input.value, content: content.input.value });
    actions.appendChild(save);
    box.appendChild(actions);
  }
}

function collectRatings(ratings) {
  const out = {};
  ratings.querySelectorAll("input").forEach((input, index) => {
    const value = input.value.trim();
    if (value) out[`Field${index + 1}`] = value;
  });
  return out;
}

async function saveScene(data) {
  // Una sola peticion: el servidor rechaza escribir un archivo que se acaba
  // de modificar, asi que tres escrituras seguidas dejaban el guardado a
  // medias (solo se guardaba el titulo).
  const params = { scene_id: state.scene.id, title: data.title, content: data.content };
  if (state.kind === "yw7") {
    params.goal = data.goal;
    params.conflict = data.conflict;
    params.outcome = data.outcome;
    params.tags = data.tags
      ? data.tags.split(";").map((t) => t.trim()).filter(Boolean)
      : [];
    params.campos_libres = collectRatings(data.ratings);
    params.status = data.status;
  }
  try {
    await post({ op: "save_scene", path: state.path, params });
    status("Guardado", "ok");
    await openProject(state.path);
    await openScene(state.scene.id);
  } catch (err) {
    status(err.message, "error");
  }
}

async function appendScene(text) {
  try {
    await post({
      op: "append_scene",
      path: state.path,
      params: { scene_id: state.scene.id, text },
    });
    status("Texto añadido", "ok");
    await openProject(state.path);
    await openScene(state.scene.id);
  } catch (err) {
    status(err.message, "error");
  }
}

async function createScene() {
  const title = prompt("Título de la escena nueva", "NEW SCENE");
  if (!title) return;
  const params = { title };
  if (state.kind === "yw7" && state.project && state.project.scenes.length) {
    params.after_scene_id = state.project.scenes[state.project.scenes.length - 1].id;
  }
  try {
    await post({ op: "create_scene", path: state.path, params });
    status("Escena creada", "ok");
    await openProject(state.path);
  } catch (err) {
    status(err.message, "error");
  }
}

async function loadTemplates() {
  try {
    const data = await api("/api/templates");
    const select = $("template");
    select.innerHTML = "";
    data.templates.forEach((template) => {
      const option = document.createElement("option");
      option.value = template.name;
      const count = template.scenes ?? template.scene_count ?? 0;
      option.textContent = `${template.name} (${count} escenas)`;
      select.appendChild(option);
    });
  } catch (err) {
    status(err.message, "error");
  }
}

async function applyTemplate() {
  const template = $("template").value;
  if (!template) return;
  if (!confirm(`Aplicar la plantilla "${template}" al guion?`)) return;
  try {
    await post({ op: "apply_template", path: state.path, params: { template } });
    status("Plantilla aplicada", "ok");
    await openProject(state.path);
  } catch (err) {
    status(err.message, "error");
  }
}

async function loadHistory() {
  try {
    const data = await api(
      `/api/history?path=${encodeURIComponent(state.path)}&limit=30`
    );
    const box = $("history");
    box.innerHTML = "";
    if (!data.entries.length) {
      box.textContent = "Sin cambios registrados.";
      return;
    }
    const table = document.createElement("table");
    const head = document.createElement("tr");
    ["Cuándo", "Autor", "Acción", "+/-"].forEach((label) => {
      const th = document.createElement("th");
      th.textContent = label;
      head.appendChild(th);
    });
    table.appendChild(head);
    data.entries.forEach((entry) => {
      const tr = document.createElement("tr");
      [
        entry.ts,
        entry.author,
        entry.action,
        `+${entry.added_lines}/-${entry.removed_lines}`,
      ].forEach((value) => {
        const td = document.createElement("td");
        td.textContent = String(value);
        tr.appendChild(td);
      });
      table.appendChild(tr);
    });
    box.appendChild(table);
  } catch (err) {
    status(err.message, "error");
  }
}

$("btn-list").onclick = listProjects;
$("btn-open").onclick = () => openProject($("project").value.trim());
$("btn-create").onclick = createScene;
$("btn-template").onclick = applyTemplate;
$("btn-history").onclick = loadHistory;
// El directorio inicial es el que tiene el servidor (--dir), no el
// directorio actual desde el que se lanzo: si no, la lista saldria vacia.
async function init() {
  try {
    const data = await api("/api/projects");
    $("dir").value = data.dir || "";
  } catch (err) {
    status(err.message, "error");
  }
  await listProjects();
}

init();

const fields = JSON.parse(document.getElementById("options").textContent);
const settings = {
  theme: "Midnight",
  pieces: "Sky",
  style: "Pixel art",
  keys: true,
  games: {},
};
try {
  if (localStorage.getItem("boredom-style") === "tui") settings.theme = "Terminal";
  Object.assign(settings, JSON.parse(localStorage.getItem("boredom-preferences")));
} catch {}
const general = [
  ["theme", "Theme", ["Midnight", "Terminal", "Plum", "Forest", "Paper"]],
  ["pieces", "Default pieces", ["Sky", "Tiles", "Digits", "Ink", "X / O"]],
  ["style", "Default rendering", ["Pixel art", "Text"]],
  ["keys", "Show keyboard shortcuts", [true, false]],
];

export function options(kind) {
  const prefs = { ...settings, ...settings.games[kind] };
  for (const [key, , choices] of fields[kind] || []) {
    if (key === "pieces" || key === "style") {
      if (!prefs[key] || prefs[key] === "General") prefs[key] = settings[key];
    } else if (prefs[key] === undefined) prefs[key] = key === "timer" || choices[0];
  }
  delete prefs.games;
  return prefs;
}
export function change(kind, key, value) {
  if (!kind) settings[key] = value;
  else (settings.games[kind] ??= {})[key] = value;
  document.documentElement.dataset.theme = settings.theme;
  document.documentElement.classList.toggle("tui", settings.theme === "Terminal");
  try {
    localStorage.setItem("boredom-preferences", JSON.stringify(settings));
  } catch {}
}
change(null, "theme", settings.theme);

export function preferences(container, kind, title, onChange) {
  function group(name, id, rows) {
    const heading = document.createElement("h2");
    heading.textContent = name;
    container.append(heading);
    for (const [key, label, choices] of rows) {
      if (key === "keyboard") continue;
      const row = document.createElement("label");
      row.textContent = label;
      const toggle = typeof choices[0] === "boolean";
      const control = document.createElement(toggle ? "input" : "select");
      const current = id ? (settings.games[id]?.[key] ?? (key === "timer" || choices[0])) : settings[key];
      if (toggle) {
        control.type = "checkbox";
        control.checked = current;
      } else {
        for (const choice of choices) control.add(new Option(choice, choice));
        control.value = current;
      }
      control.onchange = () => {
        change(id, key, toggle ? control.checked : control.value);
        onChange();
      };
      row.append(control);
      container.append(row);
    }
  }
  if (kind) group(title, kind, fields[kind]);
  group("Appearance & controls", null, general);
  const reset = document.createElement("button");
  reset.textContent = kind ? "Reset " + title + " options" : "Reset appearance";
  reset.onclick = () => {
    if (kind) delete settings.games[kind];
    else for (const [key, , choices] of general) change(null, key, choices[0]);
    change(null, "theme", settings.theme);
    container.replaceChildren();
    preferences(container, kind, title, onChange);
    onChange();
  };
  container.append(reset);
}

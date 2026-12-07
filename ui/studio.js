"use strict";
const $ = (id) => document.getElementById(id);
const pretty = (value) => JSON.stringify(value, null, 2);
const clone = structuredClone;
const kinds = {
  script: ["›_", "Deterministic"],
  agent: ["✧", "Agentic"],
  human: ["◎", "Human"],
  gate: ["◇", "Gate"],
};
const editorTabs = [
  "Identity",
  "Ports",
  "Results",
  "Implementation",
  "Policy",
  "JSON",
];
const labTabs = [
  "Timeline",
  "Result",
  "Artifacts",
  "Logs",
  "Metrics",
  "Attempts",
  "Manifest",
];
const ending = new Set(["FAILED", "SUCCEEDED", "CANCELLED", "SKIPPED"]);
let catalog,
  draft,
  ref,
  editor = "Identity",
  panel = "Timeline",
  run = null,
  source = null,
  events = [],
  dropped = 0,
  humanSegment = null,
  activeView = "build",
  fixtureValue = { inputs: {}, parameters: {} },
  visualGateRules = [],
  gateCases = [],
  authoring = null;
let pending = new Map(),
  streamKey = null,
  revision = 0,
  selection = 0;
const node = (tag, text, cls) => {
  const el = document.createElement(tag);
  if (text !== undefined) el.textContent = text;
  if (cls) el.className = cls;
  return el;
};
function message(id, text = "", bad = false) {
  $(id).textContent = text;
  $(id).classList.toggle("error", bad);
}
async function api(path, method = "GET", value, raw = false) {
  const init = { method };
  if (method === "POST") {
    init.headers = { "Content-Type": "application/json" };
    init.body = raw ? value : JSON.stringify(value);
  }
  const response = await fetch(path, init);
  const data = await response.json();
  if (!response.ok)
    throw Error(
      (data.error?.path || "Request") +
        " · " +
        (data.error?.message || response.status),
    );
  return data;
}
function action(id, fn, out = "message") {
  $(id).onclick = async () => {
    try {
      await fn();
    } catch (e) {
      message(out, e.message, true);
    }
  };
}
function tabs(id, names, current, choose) {
  const nodes = names.map((name) => {
    const b = node("button", name);
    b.setAttribute("aria-pressed", String(current === name));
    b.onclick = () => choose(name);
    return b;
  });
  $(id).replaceChildren(...nodes);
}
function changed() {
  if (authoring && draft.implementation.type !== "script") authoring.definitionEdited = true;
  ref = null;
  revision++;
  $("validation").textContent = "Draft";
  message("message");
  drawDiagram();
  drawVersions();
  controls();
  if (document.activeElement?.closest(".advanced-editor")) {
    if (draft.implementation.type === "gate") visualGateRules = parseVisualRules(draft);
    renderBuilder();
  } else {
    for (const [id, value] of [
      ["builderName", draft.metadata.name],
      ["builderDescription", draft.metadata.description],
    ]) {
      const input = $(id);
      if (input && input !== document.activeElement) input.value = value ?? "";
    }
  }
  if (run) $("cellState").textContent = "Draft";
}
function objAt(path) {
  return path.reduce((obj, key) => obj?.[key], draft);
}
function assign(path, value) {
  const obj = objAt(path.slice(0, -1));
  if (obj) obj[path.at(-1)] = value;
  changed();
}
function field(
  container,
  label,
  path,
  {
    json = false,
    rows = 3,
    options = null,
    numeric = false,
    checkbox = false,
    long = false,
  } = {},
) {
  const wrap = node("label", label);
  const v = objAt(path);
  const el = node(options ? "select" : json || long ? "textarea" : "input");
  el.dataset.field = path.join(".");
  if (options) for (const o of options) el.append(new Option(o, o));
  if (checkbox) {
    el.type = "checkbox";
    el.checked = Boolean(v);
  } else if (json || long) {
    el.rows = rows;
    el.spellcheck = false;
    el.value = json
      ? pretty(v ?? (path.at(-1) === "constraints" ? {} : []))
      : (v ?? "");
  } else {
    if (numeric) el.type = "number";
    el.value = v ?? "";
  }
  el.oninput = () => {
    if (json) {
      pending.set(el, { path, source: el.value });
      try {
        assign(path, JSON.parse(el.value));
        el.setCustomValidity("");
      } catch {
        el.setCustomValidity("Invalid JSON");
        changed();
        message("message", path.join(".") + " · invalid JSON", true);
      }
    } else
      assign(
        path,
        checkbox
          ? el.checked
          : numeric
            ? el.value === ""
              ? null
              : Number(el.value)
            : el.value,
      );
  };
  wrap.append(el);
  container.append(wrap);
  return el;
}
async function flush() {
  for (const [el, item] of pending) {
    try {
      const v = await api("/api/parse", "POST", item.source, true);
      if (item.path === null) {
        if (!v || Array.isArray(v) || typeof v !== "object")
          throw Error("Expected a definition object");
        draft = v;
      } else assign(item.path, v);
      pending.delete(el);
    } catch (e) {
      throw Error((item.path?.join(".") || "Definition") + " · " + e.message);
    }
  }
}
function drawDiagram() {
  const c = authoring?.dirty && !authoring.build && !ref ? {} : draft.contract || {},
    m = draft.metadata || {},
    impl = draft.implementation || {},
    k = kinds[impl.type] || ["?", "Unknown"];
  $("title").textContent = $("cellName").textContent =
    m.name || "Untitled step";
  $("identity").textContent =
    (draft.id || "—") + " @ " + (draft.version || "—");
  $("publication").textContent = ref ? "Published" : "Draft";
  $("implementation").textContent =
    authoring?.dirty && !authoring.build && !ref ? "Source awaiting build"
    : impl.type === "agent"
      ? impl.agent
      : k[1] + " · " + (impl.script_ref || impl.assignee || "rule");
  $("cellGlyph").textContent = k[0];
  $("cellGlyph").className = "glyph " + (kinds[impl.type] ? impl.type : "");
  $("contractInfo").textContent =
    Object.keys(c.results || {}).join(" / ") || "No results";
  $("parameters").textContent =
    Object.keys(c.parameters || {}).join(", ") || "None";
  for (const dir of ["inputs", "outputs"]) {
    const ports = Object.entries(c[dir] || {}).map(([name, p]) => {
      const el = node("div", undefined, "port");
      el.append(
        node("strong", name),
        node("small", p?.type),
        node("small", (p?.representation || "—") + " · " + (p?.format || "—")),
      );
      return el;
    });
    $(dir).replaceChildren(...(ports.length ? ports : [node("small", "None")]));
  }
  const exits = Object.keys(c.results || {}).map((name) => {
    const item = node("div", undefined, "control-exit");
    item.append(node("span", "◇", "exit-diamond"), node("strong", name));
    return item;
  });
  $("controlExits").replaceChildren(...(exits.length ? exits : [node("small", "None")]));
}

function schemaForValue(value) {
  if (value === null) return { type: "null" };
  if (Array.isArray(value)) return { type: "array", items: value.length ? schemaForValue(value[0]) : {} };
  if (typeof value === "object") {
    const properties = {};
    for (const [key, child] of Object.entries(value)) properties[key] = schemaForValue(child);
    return { type: "object", properties, required: Object.keys(value), additionalProperties: false };
  }
  if (typeof value === "number") return { type: Number.isInteger(value) ? "integer" : "number" };
  return { type: typeof value };
}
function titleType(name) {
  return name.split(/[^a-zA-Z0-9]+/).filter(Boolean)
    .map((x) => x[0].toUpperCase() + x.slice(1)).join("") + "@1";
}
function builderLabel(title, description) {
  const head = node("div", undefined, "builder-head");
  head.append(node("span", "Build · " + title, "kicker"));
  if (description) head.append(node("p", description, "muted"));
  return head;
}
function builderText(parent, label, value, onChange, { multiline = false, rows = 4, id = null } = {}) {
  const wrap = node("label", label);
  const input = node(multiline ? "textarea" : "input");
  if (id) input.id = id;
  input.value = value ?? "";
  if (multiline) input.rows = rows;
  input.oninput = () => onChange(input.value);
  wrap.append(input);
  parent.append(wrap);
  return input;
}
function simpleSchema(type) {
  return ({
    string: { type: "string" }, number: { type: "number" }, integer: { type: "integer" },
    boolean: { type: "boolean" }, object: { type: "object" },
    array: { type: "array", items: { type: "string" } },
  })[type] || { type: "string" };
}
function addPort(direction, kind, { name = null, type = "string", representation = "value",
  format = "json", schema = null, required = kind !== "human" } = {}) {
  const ports = draft.contract[direction];
  name ||= (direction === "inputs" ? "input_" : "output_") + (Object.keys(ports).length + 1);
  if (!/^[A-Za-z_][A-Za-z0-9_]{0,79}$/.test(name) || name in ports) throw Error("Invalid or duplicate port name");
  const semantic = titleType(name);
  ports[name] = {
    type: semantic,
    representation,
    format,
    required,
    schema: schema || simpleSchema(representation === "artifact" ? "object" : type),
  };
  if (direction === "inputs") {
    if (representation === "artifact" && format === "json" && kind === "gate")
      draft.bindings.inputs[name] = { target: "json_projection" };
    else if (representation === "artifact")
      draft.bindings.inputs[name] = { target: "file", path: `inputs/${name}.${format === "markdown" ? "md" : format === "text" ? "txt" : format}` };
  } else if (kind === "script") {
    draft.bindings.outputs[name] = representation === "artifact"
      ? { source: "file", path: `outputs/${name}.${format === "markdown" ? "md" : format}` }
      : { source: "value" };
  } else if (kind === "agent") {
    draft.bindings.outputs[name] = representation === "artifact"
      ? { source: "file", path: `outputs/${name}.${format === "markdown" ? "md" : format}` }
      : { source: "structured_response", field: name };
  } else if (kind === "human") {
    draft.bindings.outputs[name] = { source: "form_response", field: name };
  }
  for (const result of Object.values(draft.contract.results || {})) {
    if (result.required_outputs && direction === "outputs" && kind !== "human" && ports[name].required)
      result.required_outputs.push(name);
  }
  changed();
  refreshFixtureShape();
  buildFields();
}
function removePort(direction, name) {
  delete draft.contract[direction][name];
  delete draft.bindings[direction][name];
  if (direction === "outputs") for (const value of Object.values(draft.contract.results || {}))
    value.required_outputs = (value.required_outputs || []).filter((item) => item !== name);
  changed();
  refreshFixtureShape();
  buildFields();
}
function refreshFixtureShape() {
  const next = fixtureFor(draft);
  for (const direction of ["inputs", "parameters"])
    for (const name of Object.keys(draft.contract[direction]))
      if (Object.hasOwn(fixtureValue[direction], name)) next[direction][name] = fixtureValue[direction][name];
  fixtureValue = next;
  $("fixture").value = pretty(next);
  gateCases = [];
}
function renderPortCards(parent, direction, kind) {
  const title = direction === "inputs" ? "Inputs" : kind === "human" ? "Response fields" : "Deliverables";
  const group = node("section", undefined, "builder-group");
  const head = node("div", undefined, "builder-group-head");
  head.append(node("h3", title));
  const fields = node("div", undefined, "actions port-authoring");
  fields.dataset.portEditor = direction;
  const name = node("input");
  name.placeholder = "port_name";
  name.setAttribute("aria-label", title + " name");
  const type = node("select");
  type.setAttribute("aria-label", title + " format");
  for (const [label, value] of [
    ["Text", "string"], ["Integer", "integer"], ["Number", "number"], ["Boolean", "boolean"],
    ["List of text", "array"], ["JSON object", "object"],
    ...(kind === "human" && direction === "outputs" ? [] : [
      ["Markdown artifact", "artifact:markdown"], ["Text artifact", "artifact:text"],
      ["JSON artifact", "artifact:json"], ["CSV artifact", "artifact:csv"],
    ]),
  ]) type.append(new Option(label, value));
  const requiredLabel = node("label", "Required");
  const required = node("input");
  required.type = "checkbox";
  required.checked = direction === "inputs" || kind !== "human";
  requiredLabel.prepend(required);
  const add = node("button", direction === "inputs" ? "＋ Add input" : "＋ Add field");
  add.onclick = () => {
    const artifact = type.value.startsWith("artifact:");
    try {
      addPort(direction, kind, { name: name.value.trim() || null, type: type.value,
        representation: artifact ? "artifact" : "value",
        format: artifact ? type.value.split(":")[1] : "json", required: required.checked });
    } catch (error) { message("message", error.message, true); }
  };
  fields.append(name, type, requiredLabel, add);
  group.append(head, fields);
  for (const [name, port] of Object.entries(draft.contract[direction] || {})) {
    const row = node("div", undefined, "builder-port");
    row.append(node("span", direction === "inputs" ? "○" : "□", "shape-mark"),
      node("strong", name), node("small", `${port.type} · ${port.representation}`));
    const del = node("button", "Remove");
    del.onclick = () => removePort(direction, name);
    row.append(del);
    group.append(row);
  }
  parent.append(group);
}
function renderBusinessResults(box, kind) {
  const results = node("section", undefined, "builder-group");
  results.append(node("h3", kind === "human" ? "Actions and required fields" : "Business results"));
  for (const [name, config] of Object.entries(draft.contract.results)) {
    const row = node("div", undefined, "action-fields");
    row.dataset.businessResult = name;
    row.append(node("strong", name));
    for (const output of Object.keys(draft.contract.outputs)) {
      const label = node("label", output);
      const check = node("input");
      check.type = "checkbox";
      check.checked = config.required_outputs.includes(output);
      check.onchange = () => {
        config.required_outputs = check.checked ? [...config.required_outputs, output]
          : config.required_outputs.filter((item) => item !== output);
        changed();
      };
      label.prepend(check);
      row.append(label);
    }
    const remove = node("button", "Remove " + name);
    remove.disabled = Object.keys(draft.contract.results).length === 1;
    remove.onclick = () => { delete draft.contract.results[name]; changed(); renderBuilder(); };
    row.append(remove);
    results.append(row);
  }
  const name = node("input");
  name.id = "newAction";
  name.placeholder = kind === "human" ? "REQUEST_CHANGES" : "REVIEW_REQUIRED";
  const add = node("button", kind === "human" ? "＋ Add action" : "＋ Add result");
  add.onclick = () => {
    const value = name.value.trim().toUpperCase();
    if (!/^[A-Z_][A-Z0-9_]{0,79}$/.test(value) || Object.hasOwn(draft.contract.results, value)) {
      message("message", "Enter a unique result name.", true);
      return;
    }
    draft.contract.results[value] = { required_outputs: [] };
    changed();
    renderBuilder();
  };
  results.append(name, add);
  box.append(results);
}
function parseVisualRules(definition) {
  const comparison = /^(\(*)(inputs\.([A-Za-z_]\w*)(?:\.([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*))?)\s*(<=|>=|==|!=|<|>)\s*(parameters\.[A-Za-z_]\w*|true|false|null|-?\d+(?:\.\d+)?(?:[Ee][+-]?\d+)?|"[A-Za-z0-9_ .-]*"|'[A-Za-z0-9_ .-]*')\s*(\)*)$/;
  return (definition.implementation.rules || []).map((rule) => {
    const segments = rule.when.split(/(&&|\|\|)/);
    const conditions = [];
    for (let index = 0; index < segments.length; index += 2) {
      const match = segments[index].trim().match(comparison);
      if (!match) return { ...rule, conditions: null };
      const [, open, , input, field, op, operand, close] = match;
      const port = definition.contract.inputs[input];
      if (!port || (field && !fieldSchema(port.schema, field))) return { ...rule, conditions: null };
      conditions.push({
        input, field: field || "", op, operand, open: open.length, close: close.length,
        join: segments[index - 1] === "||" ? "OR" : "AND",
      });
    }
    return { ...rule, conditions };
  });
}
function fieldSchema(schema, path) {
  return path ? path.split(".").reduce((current, field) => current?.properties?.[field], schema) : schema;
}
function visualFields(schema, prefix = "") {
  return Object.entries(schema?.properties || {}).flatMap(([key, child]) => {
    const name = prefix + key;
    return [name, ...visualFields(child, name + ".")];
  });
}
function conditionText(condition, index) {
  const join = index ? (condition.join === "OR" ? "|| " : "&& ") : "";
  const left = "inputs." + condition.input + (condition.field ? "." + condition.field : "");
  return join + "(".repeat(condition.open || 0) + left + " " + condition.op + " " +
    condition.operand + ")".repeat(condition.close || 0);
}
function renderDecisionBuilder(parent) {
  const inputs = node("section", undefined, "builder-group");
  const head = node("div", undefined, "builder-group-head");
  head.append(node("h3", "JSON artifact inputs"));
  const add = node("button", "＋ Add JSON input");
  add.onclick = () => {
    const index = Object.keys(draft.contract.inputs).length + 1;
    const name = index === 1 ? "coverage_report" : index === 2 ? "quality_report" : `report_${index}`;
    addPort("inputs", "gate", { name, type: "object", representation: "artifact", format: "json", schema: { type: "object", properties: {}, additionalProperties: true } });
    renderBuilder();
  };
  head.append(add);
  inputs.append(head);
  for (const [name, port] of Object.entries(draft.contract.inputs || {})) {
    const card = node("div", undefined, "schema-card");
    card.append(node("strong", name), node("small", `${port.type} · ${port.format} Artifact`));
    const example = node("textarea");
    example.rows = 3;
    const sample = {};
    for (const [key, child] of Object.entries(port.schema?.properties || {}))
      sample[key] = child.const ?? child.enum?.[0] ?? ({ integer: 0, number: 0, boolean: false, string: "" })[child.type] ?? null;
    example.value = pretty(sample);
    example.setAttribute("aria-label", name + " example JSON");
    example.onchange = () => {
      try {
        const schema = schemaForValue(JSON.parse(example.value));
        if (!Object.keys(port.schema.properties || {}).length) {
          port.schema = schema;
          changed();
          renderBuilder();
        }
      } catch { message("message", "Example must be valid JSON", true); }
    };
    card.append(node("label", "Example JSON"), example);
    const del = node("button", "Remove input");
    del.onclick = () => removePort("inputs", name);
    card.append(del);
    inputs.append(card);
  }
  parent.append(inputs);
  if (!draft.implementation.rules) {
    parent.append(node("p", "This revision uses the original two-branch rule. Edit the expression under Advanced contract editor → Implementation."));
    parent.append(node("pre", draft.implementation.rule));
    return;
  }
  const group = node("section", undefined, "builder-group");
  const headRules = node("div", undefined, "builder-group-head");
  headRules.append(node("h3", "Decision rules"));
  const addRule = node("button", "＋ Add rule");
  addRule.onclick = () => {
    const first = Object.entries(draft.contract.inputs)[0];
    if (!first) {
      message("message", "Add a JSON artifact input first.", true);
      return;
    }
    const firstField = Object.keys(first[1].schema?.properties || {})[0] || "";
    visualGateRules.push({ conditions: [{ input: first[0], field: firstField, op: "==", operand: "0", join: "AND" }], result: `RESULT_${visualGateRules.length + 1}` });
    syncGateRules();
    renderBuilder();
  };
  headRules.append(addRule);
  group.append(headRules);
  visualGateRules.forEach((rule, ruleIndex) => {
    const card = node("div", undefined, "rule-card");
    card.append(node("strong", `Rule ${ruleIndex + 1}`));
    if (!rule.conditions) {
      card.append(node("p", "This expression is preserved. Use Advanced contract editor → Implementation to edit it."),
        node("pre", rule.when));
      group.append(card);
      return;
    }
    const commitConditions = () => {
      rule.when = rule.conditions.map(conditionText).join(" ");
      syncGateRules();
    };
    rule.conditions.forEach((condition, conditionIndex) => {
      const row = node("div", undefined, "rule-fields");
      if (conditionIndex) {
        const join = node("select");
        join.setAttribute("aria-label", "Combine condition");
        for (const op of ["AND", "OR"]) join.append(new Option(op, op));
        join.value = condition.join || "AND";
        join.onchange = () => { condition.join = join.value; commitConditions(); };
        row.append(join);
      }
      const inputSelect = node("select");
      for (const name of Object.keys(draft.contract.inputs)) inputSelect.append(new Option(name, name));
      inputSelect.value = condition.input;
      inputSelect.onchange = () => {
        condition.input = inputSelect.value;
        condition.field = Object.keys(draft.contract.inputs[condition.input]?.schema?.properties || {})[0] || "";
        commitConditions();
        renderBuilder();
      };
      const fieldSelect = node("select");
      fieldSelect.append(new Option("Whole value", ""));
      for (const name of visualFields(draft.contract.inputs[condition.input]?.schema)) fieldSelect.append(new Option(name, name));
      fieldSelect.value = condition.field || "";
      fieldSelect.onchange = () => { condition.field = fieldSelect.value; commitConditions(); };
      const operators = node("select");
      for (const op of ["==", "!=", ">", ">=", "<", "<="]) operators.append(new Option(op, op));
      operators.value = condition.op;
      operators.onchange = () => { condition.op = operators.value; commitConditions(); };
      const value = node("input");
      const literal = condition.operand;
      value.value = /^["']/.test(literal) ? literal.slice(1, -1) : literal;
      value.setAttribute("aria-label", "rule comparison value");
      value.oninput = () => {
        const type = fieldSchema(draft.contract.inputs[condition.input]?.schema, condition.field)?.type;
        const text = value.value;
        condition.operand = /^parameters\.[A-Za-z_]\w*$/.test(text) ||
          ["integer", "number", "boolean", "null"].includes(type)
          ? text : JSON.stringify(text);
        commitConditions();
      };
      row.append(inputSelect, fieldSelect, operators, value);
      if (conditionIndex) {
        const removeCondition = node("button", "×");
        removeCondition.onclick = () => { rule.conditions.splice(conditionIndex, 1); commitConditions(); renderBuilder(); };
        row.append(removeCondition);
      }
      const groups = node("details", undefined, "rule-groups");
      groups.append(node("summary", "Group boundaries" + (condition.open || condition.close ? " · active" : "")));
      for (const [key, title] of [["open", "Opening parentheses before this condition"], ["close", "Closing parentheses after this condition"]]) {
        const label = node("label", title);
        const count = node("input");
        count.type = "number";
        count.min = "0";
        count.max = "12";
        count.value = condition[key] || 0;
        count.oninput = () => {
          condition[key] = Math.min(12, Math.max(0, Number.parseInt(count.value, 10) || 0));
          commitConditions();
        };
        label.append(count);
        groups.append(label);
      }
      card.append(row, groups);
    });
    const buttons = node("div", undefined, "rule-actions");
    const and = node("button", "＋ AND condition");
    and.onclick = () => {
      const first = Object.entries(draft.contract.inputs)[0];
      if (!first) return;
      rule.conditions.push({ input: first[0], field: Object.keys(first[1].schema?.properties || {})[0] || "", op: "==", operand: "0", join: "AND" });
      commitConditions(); renderBuilder();
    };
    const result = node("input");
    result.value = rule.result;
    result.setAttribute("aria-label", "business result");
    result.onchange = () => {
      rule.result = chooseGateResult(rule.result, result.value);
      result.value = rule.result;
      syncGateRules();
    };
    const remove = node("button", "Remove rule");
    remove.onclick = () => { visualGateRules.splice(ruleIndex, 1); syncGateRules(); renderBuilder(); };
    buttons.append(and, node("label", "Then result"), result, remove);
    card.append(buttons);
    group.append(card);
  });
  const otherwise = builderText(group, "Otherwise result", draft.implementation.default, () => {});
  otherwise.oninput = null;
  otherwise.onchange = () => {
    draft.implementation.default = chooseGateResult(draft.implementation.default, otherwise.value);
    otherwise.value = draft.implementation.default;
    syncGateRules();
  };
  parent.append(group);
}
function chooseGateResult(previous, value) {
  const name = value.trim().toUpperCase().replace(/[^A-Z0-9_]/g, "_");
  if (!/^[A-Z_][A-Z0-9_]{0,79}$/.test(name)) {
    message("message", "Enter a valid result name.", true);
    return previous;
  }
  if (!Object.hasOwn(draft.contract.results, name)) {
    const prior = Object.hasOwn(draft.contract.results, previous)
      ? draft.contract.results[previous] : { required_outputs: [] };
    draft.contract.results[name] = clone(prior);
  }
  return name;
}
function syncGateRules() {
  const implementation = draft.implementation;
  implementation.rules = visualGateRules.map((rule) => ({
    when: rule.when ?? rule.conditions.map(conditionText).join(" "),
    result: rule.result,
  }));
  for (const name of [implementation.default, ...implementation.rules.map((rule) => rule.result)]) {
    if (name && !Object.hasOwn(draft.contract.results, name))
      draft.contract.results[name] = { required_outputs: [] };
  }
  changed();
}
function authoringState(info = null, text = null) {
  const entry = info?.entry || (info ? null : "step.py");
  return {
    base: info, entry, selected: entry || info?.authoring_files[0],
    edits: info ? {} : { [entry]: text }, key: info?.archive,
    build: null, dirty: !info, cache: Object.create(null), preview: null,
  };
}
function codeChanged(state) {
  state.dirty = true;
  state.key = null;
  state.build = null;
  state.preview = null;
  state.test = null;
  ref = null;
  revision++;
  selection++;
  sessionStorage.removeItem("studio.execution");
  run = null;
  source?.close();
  source = null;
  streamKey = null;
  events = [];
  drawRun();
  drawDiagram();
  controls();
  $("validation").textContent = "Source changed";
  $("sourceStatus").textContent = "Source changed. Create and authorize a new snapshot.";
  const capture = $("captureSource");
  if (capture) capture.disabled = false;
  const original = $("exportAuthoringPackage");
  if (original) original.textContent = "Download original package";
  if ($("sourceCommand")) $("sourceCommand").textContent = "";
}
function sourcePath(key, endpoint = "") {
  return "/api/authoring/packages/" + key + endpoint;
}
function packageEndpoint(ref) {
  return "/api/definitions/" + encodeURIComponent(ref.id) + "/" +
    encodeURIComponent(ref.version) + "/" + ref.digest;
}
function renderAuthoring(box) {
  const state = authoring;
  const editable = draft.implementation.type === "script";
  const files = new Set(state.base?.authoring_files || []);
  for (const [name, text] of Object.entries(state.edits)) {
    if (text === null) files.delete(name);
    else files.add(name);
  }
  const section = node("section", undefined, "builder-group source-editor");
  const filePicker = node("select");
  filePicker.setAttribute("aria-label", "Authoring file");
  for (const name of [...files].sort()) filePicker.append(new Option(name, name));
  filePicker.value = state.selected || "";
  if (files.size) section.append(filePicker);
  const area = node("textarea");
  area.id = "codeSource";
  area.rows = 14;
  area.spellcheck = false;
  area.setAttribute("aria-label", "Authoring file contents");
  area.readOnly = true;
  let loadSequence = 0;
  async function openFile() {
    const sequence = ++loadSequence;
    const name = filePicker.value;
    state.selected = name;
    area.readOnly = true;
    area.value = "";
    const present = Object.hasOwn(state.edits, name);
    if (present) area.value = state.edits[name] ?? "";
    else if (state.base && name) {
      try {
        if (!Object.hasOwn(state.cache, name)) {
          const response = await fetch(sourcePath(state.base.archive, "/file?authoring=1&name=" + encodeURIComponent(name)));
          if (!response.ok) throw Error("Could not retrieve the authoring file");
          const content = await response.arrayBuffer();
          if (content.byteLength > 512 * 1024) throw Error("Download the package to inspect this large file");
          const text = new TextDecoder("utf-8", { fatal: true }).decode(content);
          if (text.includes("\0")) throw Error("Download the package to inspect this binary file");
          state.cache[name] = text;
        }
        if (sequence !== loadSequence) return;
        area.value = state.cache[name];
      } catch {
        if (sequence === loadSequence) area.value = "This file is available in the original package download.";
        return;
      }
    }
    area.readOnly = !editable || !name;
  }
  filePicker.onchange = openFile;
  area.oninput = () => { state.edits[filePicker.value] = area.value; codeChanged(state); };
  if (files.size) section.append(area);
  if (editable) {
    const newFile = node("input");
    newFile.placeholder = "helpers.py";
    newFile.setAttribute("aria-label", "New authoring file path");
    const add = node("button", "Add file");
    add.onclick = () => {
      const name = newFile.value.trim();
      if (!/^[A-Za-z0-9_][A-Za-z0-9_.-]*(\/[A-Za-z0-9_][A-Za-z0-9_.-]*)*$/.test(name) || files.has(name)) {
        message("message", "Choose a new relative file path.", true);
        return;
      }
      state.edits[name] = "";
      state.selected = name;
      codeChanged(state);
      renderBuilder();
    };
    const remove = node("button", "Remove selected file");
    remove.disabled = files.size < 2;
    remove.onclick = () => {
      state.edits[state.selected] = null;
      state.selected = [...files].find((name) => name !== state.selected);
      if (!files.has(state.entry) || state.edits[state.entry] === null) state.entry = state.selected;
      codeChanged(state);
      renderBuilder();
    };
    const chooseEntry = node("button", "Use selected file as entry");
    chooseEntry.onclick = () => {
      if (!state.selected?.endsWith(".py")) {
        message("message", "Select a Python entry file.", true);
        return;
      }
      state.entry = state.selected;
      codeChanged(state);
      renderBuilder();
    };
    const tools = node("div", undefined, "actions");
    tools.append(newFile, add, remove, chooseEntry);
    section.append(tools, node("small", "Entry file · " + (state.entry || "select a Python file")));
  }
  const status = node("p");
  status.id = "sourceStatus";
  status.setAttribute("role", "status");
  const command = node("code");
  command.id = "sourceCommand";
  const controlsRow = node("div", undefined, "actions");
  const capture = node("button", "Analyze and snapshot", "primary");
  capture.id = "captureSource";
  capture.disabled = !state.dirty;
  capture.onclick = async () => {
    const token = selection;
    try {
      const result = await api("/api/source-snapshots", "POST", {
        entry: state.entry, edits: state.edits, base: state.base?.archive || null,
      });
      if (state !== authoring || token !== selection) return;
      state.key = result.snapshot;
      state.preview = result.preview;
      state.dirty = false;
      renderBuilder();
      drawDiagram();
      controls();
    } catch (e) { message("message", e.message, true); }
  };
  const refresh = node("button", "Check authorization");
  refresh.id = "checkAuthorization";
  refresh.onclick = async () => {
    const key = state.key;
    try {
      const result = await api("/api/authoring/" + key);
      if (state !== authoring || state.key !== key) return;
      if (!result.authorized) {
        status.textContent = "Awaiting operator authorization for " + key;
        return;
      }
      const updated = authoringState(result);
      updated.key = key;
      updated.build = result;
      select(result.definition, null, updated);
      $("validation").textContent = "Built and authorized";
    } catch (e) { message("message", e.message, true); }
  };
  if (editable) controlsRow.append(capture);
  if (state.key && !state.build && !ref) controlsRow.append(refresh);
  section.append(controlsRow, status);
  if (state.definitionEdited) {
    status.textContent = "Edited definition · authoring files belong to the original package";
  } else if (state.build) {
    status.textContent = "Built and authorized · " + state.build.package_digest;
  } else if (ref) {
    status.textContent = "Published source · " + state.base.package_digest;
  } else if (state.key) {
    status.textContent = "Awaiting operator authorization for " + state.key;
    const quote = (value) => "'" + String(value).replaceAll("'", "'\"'\"'") + "'";
    command.textContent = ".venv/bin/python -m factory step authorize " + state.key +
      " --data " + quote(catalog.data_directory);
    section.append(node("p", "Review the files, then run this command in the repository terminal."), command);
  } else {
    status.textContent = "Source changes await analysis and build.";
  }
  if (state.preview) {
    const { function: name, inputs, output } = state.preview;
    const preview = node("p", name + "(" + inputs.map((port) => port.name + " · " + port.type).join(", ") + ") → " + output);
    preview.id = "codePreview";
    section.append(preview, node("small", "Signature preview from static analysis. Build resolves the canonical contract."));
  }
  if (state.base) {
    section.append(node("small", "Declared dependencies · " + (state.base.dependencies.join(", ") || "none")));
    const original = node("a", state.dirty || state.definitionEdited ? "Download original package" : "Export Step Package");
    original.id = "exportAuthoringPackage";
    original.href = sourcePath(state.base.archive);
    original.download = draft.id + ".dfstep";
    section.append(original);
  }
  box.append(section);
  if (files.size) openFile();
}
function renderBuilder() {
  const box = $("builder");
  if (!box || !draft || !catalog) return;
  box.replaceChildren();
  const kind = draft.implementation.type;
  const titles = { script: authoring ? "Code Builder" : "Registered Script",
    agent: "Agent Builder", human: "Interaction Builder", gate: "Decision Builder" };
  box.append(builderLabel(titles[kind] || "Step Builder", {
    script: authoring ? "Edit Python source and authorize the exact snapshot locally." : "",
    agent: "Describe the mission, select a registered agent, and define its inputs and deliverables.",
    human: "Design a durable interaction with fields, actions, and action-specific requirements.",
    gate: "Select fields from JSON artifacts and build exclusive decision rules.",
  }[kind]));
  if (kind !== "script" || !authoring) {
    builderText(box, "Component name", draft.metadata.name, (value) => { draft.metadata.name = value; changed(); }, { id: "builderName" });
    builderText(box, "Description", draft.metadata.description, (value) => { draft.metadata.description = value; changed(); }, { id: "builderDescription" });
  }
  if (authoring) renderAuthoring(box);
  if (kind === "script" && !authoring) {
    box.append(node("p", "Registered implementation · " + draft.implementation.script_ref));
  }
  if (kind === "agent") {
    const selection = node("label", "Registered agent");
    const agent = node("select");
    agent.id = "builderAgent";
    for (const item of catalog.agents || [])
      agent.append(new Option(item.id + (item.models.includes("fixture") ? " · simulated" : ""), item.id));
    agent.value = draft.implementation.agent;
    agent.onchange = () => {
      const chosen = catalog.agents.find((item) => item.id === agent.value);
      draft.implementation.agent = chosen.id;
      if (chosen.models.length) draft.implementation.model = chosen.models[0];
      changed();
      renderBuilder();
    };
    selection.append(agent); box.append(selection);
    const registered = (catalog.agents || []).find((item) => item.id === draft.implementation.agent);
    const models = registered?.models?.length ? registered.models : [draft.implementation.model];
    const modelLabel = node("label", "Model");
    const model = node("select");
    for (const value of models) model.append(new Option(value, value));
    model.value = draft.implementation.model;
    model.onchange = () => { draft.implementation.model = model.value; changed(); };
    modelLabel.append(model); box.append(modelLabel);
    builderText(box, "Mission prompt", draft.implementation.prompt, (value) => { draft.implementation.prompt = value; changed(); }, { multiline: true, rows: 5, id: "builderPrompt" });
    renderPortCards(box, "inputs", kind); renderPortCards(box, "outputs", kind);
    renderBusinessResults(box, kind);
  }
  if (kind === "human") {
    builderText(box, "Instructions", draft.implementation.instructions, (value) => { draft.implementation.instructions = value; changed(); }, { multiline: true, rows: 4, id: "builderInstructions" });
    builderText(box, "Assigned to", draft.implementation.assignee, (value) => { draft.implementation.assignee = value; changed(); }, { id: "builderAssignee" });
    renderPortCards(box, "inputs", kind); renderPortCards(box, "outputs", kind);
    renderBusinessResults(box, kind);
    const preview = node("details", undefined, "interaction-preview");
    preview.append(node("summary", "Preview interaction"), node("p", draft.implementation.instructions));
    const decision = node("select");
    decision.setAttribute("aria-label", "Preview action");
    for (const name of Object.keys(draft.contract.results)) decision.append(new Option(name, name));
    const fields = node("div");
    decision.onchange = () => renderResponseControls(fields, draft, decision.value);
    preview.append(decision, fields);
    decision.onchange();
    box.append(preview);
  }
  if (kind === "gate") renderDecisionBuilder(box);
}
function buildFields() {
  const box = $("fields");
  box.replaceChildren();
  renderBuilder();
  if (authoring && draft.implementation.type === "script") {
    $("editorTabs").replaceChildren();
    box.append(node("pre", authoring.build || ref ? pretty(draft) : "The SDK supplies the contract after authorization."));
    return;
  }
  tabs("editorTabs", editorTabs, editor, async (name) => {
    try {
      await flush();
      editor = name;
      buildFields();
    } catch (e) {
      message("message", e.message, true);
    }
  });
  if (editor === "JSON") {
    const label = node("label", "Canonical definition");
    const el = node("textarea");
    el.id = "raw";
    el.rows = 22;
    el.spellcheck = false;
    el.value = pretty(draft);
    el.oninput = () => {
      pending.set(el, { path: null, source: el.value });
      try {
        const val = JSON.parse(el.value);
        if (val && typeof val === "object" && !Array.isArray(val)) draft = val;
      } catch {}
      changed();
    };
    label.append(el);
    box.append(label);
    return;
  }
  if (editor === "Identity") {
    for (const [label, path] of [
      ["Component ID", ["id"]],
      ["Version", ["version"]],
      ["Name", ["metadata", "name"]],
      ["Description", ["metadata", "description"]],
      ["Category", ["metadata", "category"]],
      ["Owner", ["metadata", "owner"]],
    ]) {
      field(box, label, path, { long: label === "Description" });
    }
    for (const key of ["tags", "capabilities"])
      field(box, key, ["metadata", key], { json: true, rows: 2 });
  }
  if (editor === "Ports") {
    for (const dir of ["inputs", "outputs"]) {
      const head = node("div", undefined, "section-head");
      head.append(
        node("h3", dir === "inputs" ? "Input ports" : "Output ports"),
      );
      const add = node("button", "＋ Port");
      add.dataset.add = dir;
      add.onclick = async () => {
        try {
          await flush();
          const name = prompt("Port name");
          if (!name) return;
          const ports = draft.contract[dir];
          if (!/^[a-zA-Z_][a-zA-Z0-9_]{0,79}$/.test(name) || name in ports)
            throw Error("Invalid or duplicate port name");
          ports[name] = {
            type: "String@1",
            representation: "value",
            format: "json",
            required: false,
            schema: { type: "string" },
          };
          changed();
          buildFields();
        } catch (e) {
          message("message", e.message, true);
        }
      };
      head.append(add);
      box.append(head);
      for (const name of Object.keys(draft.contract?.[dir] || {})) {
        const group = node("details", undefined, "field-group");
        group.append(node("summary", name));
        const base = ["contract", dir, name];
        for (const [label, key, opts] of [
          ["Semantic type", "type", {}],
          [
            "Representation",
            "representation",
            { options: ["value", "artifact", "reference"] },
          ],
          ["Format", "format", {}],
          ["Required", "required", { checkbox: true }],
          ["JSON Schema", "schema", { json: true }],
          ["Constraints", "constraints", { json: true }],
        ]) {
          field(group, label, [...base, key], opts);
        }
        const remove = node("button", "Remove port");
        remove.onclick = async () => {
          try {
            await flush();
            delete draft.contract[dir][name];
            delete draft.bindings?.[dir]?.[name];
            if (dir === "outputs")
              for (const v of Object.values(draft.contract.results))
                v.required_outputs = v.required_outputs.filter(
                  (n) => n !== name,
                );
            changed();
            buildFields();
          } catch (e) {
            message("message", e.message, true);
          }
        };
        group.append(remove);
        box.append(group);
      }
    }
    field(box, "Parameters", ["contract", "parameters"], {
      json: true,
      rows: 5,
    });
  }
  if (editor === "Results") {
    for (const [key, label] of [
      ["results", "Result variants & postconditions"],
      ["preconditions", "Preconditions"],
      ["invariants", "Invariants"],
    ])
      field(box, label, ["contract", key], { json: true, rows: 4 });
  }
  if (editor === "Implementation") {
    const chooser = field(box, "Strategy", ["implementation", "type"], {
      options: Object.keys(kinds),
    });
    chooser.oninput = () => {
      draft.implementation = clone(
        catalog.templates[chooser.value].definition.implementation,
      );
      changed();
      buildFields();
    };
    for (const [k, v] of Object.entries(draft.implementation || {})) {
      if (k !== "type")
        field(box, k, ["implementation", k], {
          long: ["prompt", "instructions", "rule"].includes(k),
        });
    }
    for (const k of ["inputs", "outputs"])
      field(box, k + " bindings", ["bindings", k], { json: true, rows: 5 });
  }
  if (editor === "Policy") {
    for (const key of Object.keys(draft.policy || {}))
      field(box, key, ["policy", key], { numeric: true });
    for (const k of ["requirements", "permissions", "effects"])
      field(box, k, [k], { json: true });
  }
}
function controls() {
  const active = run && !ending.has(run.status);
  const sourcePending = authoring && !ref && !authoring.build && !authoring.definitionEdited;
  $("run").disabled = !draft || Boolean(active) || Boolean(sourcePending);
  $("publish").disabled = Boolean(authoring && !authoring.definitionEdited && (!authoring.build || !authoring.test || ref));
  $("validate").disabled = Boolean(sourcePending);
  $("run").textContent = ref ? "▷ Run published step" : "▷ Run draft";
  $("cancel").disabled = !active || run.status === "CANCELLING";
}
function drawCatalog() {
  const search = $("search").value.toLowerCase(),
    filter = $("filter").value;
  const list = catalog.definitions.filter(
    ({ definition: d }) =>
      (!filter || filter === d.implementation.type) &&
      [
        d.id,
        d.version,
        d.implementation.type,
        d.metadata.name,
        d.metadata.category,
        ...d.metadata.tags,
      ]
        .join(" ")
        .toLowerCase()
        .includes(search),
  );
  $("count").textContent = list.length;
  $("catalog").replaceChildren(
    ...list.map(({ definition: d, ref: r }) => {
      const kind = d.implementation.type,
        k = kinds[kind];
      const el = node(
        "button",
        undefined,
        "catalog-item" + (ref?.digest === r.digest ? " active" : ""),
      );
      el.dataset.component = d.id;
      const meta = node("span");
      meta.append(
        node("strong", d.metadata.name),
        node("small", k[1] + " · v" + d.version),
      );
      el.append(node("span", k[0], "glyph " + kind), meta);
      el.onclick = () => select(d, r);
      return el;
    }),
  );
  $("history").replaceChildren(
    ...catalog.runs.slice(0, 10).map((r) => {
      const b = node("button");
      b.append(node("span", r.id.slice(0, 8)), node("span", r.status));
      b.onclick = async () => {
        try {
          await restore(r.id);
        } catch (e) {
          message("runMessage", e.message, true);
        }
      };
      return b;
    }),
  );
}
function fixtureFor(d) {
  const f = clone(
    catalog.templates[d.implementation?.type]?.fixture || {
      inputs: {},
      parameters: {},
    },
  );
  for (const dir of ["inputs", "parameters"]) {
    const values = {};
    for (const [n, p] of Object.entries(d.contract?.[dir] || {})) {
      if (!p || typeof p !== "object") continue;
      if (Object.hasOwn(f[dir], n)) values[n] = f[dir][n];
      else if (Object.hasOwn(p, "default")) values[n] = p.default;
      else if (p.required) {
        const s = p.schema || {};
        values[n] =
          s.enum?.[0] ??
          s.const ??
          {
            object: {},
            array: [],
            number: s.minimum || 0,
            integer: s.minimum || 0,
            boolean: false,
            string: "",
          }[s.type] ??
          null;
      }
    }
    f[dir] = values;
  }
  return f;
}
function setView(name) {
  activeView = name;
  $("buildView").hidden = name !== "build";
  document.querySelector(".lab").hidden = name !== "test";
  $("versionsView").hidden = name !== "versions";
  document.querySelector(".workspace").classList.toggle("test-mode", name === "test");
  document.querySelector(".workspace").classList.toggle("versions-mode", name === "versions");
  for (const [id, value] of [["viewBuild", "build"], ["viewTest", "test"], ["viewVersions", "versions"]])
    $(id).setAttribute("aria-pressed", String(name === value));
  $("workspaceState").textContent = name === "build" ? "Draft authoring"
    : name === "test" ? "Supervised local test" : "Published history";
  if (name === "test") {
    renderFixtureForm();
    renderGateCases();
  }
  if (name === "versions") drawVersions();
}
function renderFixtureForm() {
  const form = $("fixtureForm");
  if (!form || !draft) return;
  form.replaceChildren();
  $("expectedOutputLabel").hidden = !authoring?.build || !draft.contract.outputs.result
    || draft.contract.outputs.result.representation !== "value";
  const groups = [["inputs", draft.contract.inputs], ["parameters", draft.contract.parameters]];
  for (const [direction, ports] of groups) for (const [name, port] of Object.entries(ports || {})) {
    const label = node("label", (direction === "inputs" ? "Input" : "Parameter") + " · " + name);
    const binding = direction === "inputs" ? draft.bindings.inputs?.[name] : null;
    const value = fixtureValue[direction]?.[name] ?? port.default ??
      (port.schema?.type === "object" ? {} : port.schema?.type === "array" ? [] :
        port.schema?.type === "boolean" ? false : port.schema?.type === "number" ||
        port.schema?.type === "integer" ? 0 : "");
    let control;
    if (binding?.target === "json_projection"
        || (binding?.target !== "file" && ["object", "array"].includes(port.schema?.type))) {
      control = node("textarea");
      control.rows = 3;
      control.value = pretty(value);
      control.onchange = () => {
        try {
          fixtureValue[direction][name] = JSON.parse(control.value);
          $("fixture").value = pretty(fixtureValue);
          message("runMessage");
        } catch { message("runMessage", "Enter valid JSON for " + name, true); }
      };
    } else if (binding?.target === "file") {
      control = node("textarea");
      control.rows = 3;
      control.value = typeof value === "string" ? value : "";
      control.oninput = () => {
        fixtureValue[direction][name] = control.value;
        $("fixture").value = pretty(fixtureValue);
      };
    } else if (port.schema?.type === "boolean") {
      control = node("select");
      control.append(new Option("false", "false"), new Option("true", "true"));
      control.value = String(value);
      control.onchange = () => {
        fixtureValue[direction][name] = control.value === "true";
        $("fixture").value = pretty(fixtureValue);
      };
    } else {
      control = node("input");
      if (port.schema?.type === "number" || port.schema?.type === "integer") control.type = "number";
      control.value = typeof value === "string" ? value : String(value);
      control.oninput = () => {
        fixtureValue[direction][name] = port.schema?.type === "integer" ? Number.parseInt(control.value || "0", 10)
          : port.schema?.type === "number" ? Number(control.value || "0") : control.value;
        $("fixture").value = pretty(fixtureValue);
      };
    }
    label.append(control);
    control.dataset.fixture = direction + "." + name;
    if (["file", "json_projection"].includes(binding?.target)) {
      const file = node("input");
      file.type = "file";
      file.setAttribute("aria-label", "Load fixture file for " + name);
      file.onchange = async () => {
        try {
          const selected = file.files[0];
          if (!selected || selected.size > 512 * 1024) throw Error("Select a text fixture up to 512 KiB.");
          control.value = await selected.text();
          control.dispatchEvent(new Event("input"));
          control.dispatchEvent(new Event("change"));
        } catch (error) { message("runMessage", error.message, true); }
      };
      label.append(file);
    }
    form.append(label);
  }
  if (!form.childElementCount) form.append(node("small", "This Step has no data inputs."));
}
function parseFixtureValue(text, schema) {
  if (schema?.type === "string") return text;
  return JSON.parse(text);
}
function renderResponseControls(form, definition, result, update = null, values = {}) {
  const requiredOutputs = definition.contract.results[result]?.required_outputs || [];
  form.replaceChildren();
  for (const [name, port] of Object.entries(definition.contract.outputs)) {
    const key = definition.bindings.outputs[name]?.field || name;
    const required = port.required || requiredOutputs.includes(name);
    const label = node("label", name + (required ? " (required)" : ""));
    const choices = port.schema.enum || (port.schema.type === "boolean" ? [true, false] : null);
    const input = node(choices ? "select" : ["array", "object"].includes(port.schema.type) ? "textarea" : "input");
    if (choices) {
      input.append(new Option("Choose a value", ""));
      for (const value of choices) input.append(new Option(String(value), JSON.stringify(value)));
    } else if (["integer", "number"].includes(port.schema.type)) {
      input.type = "number";
      input.step = port.schema.type === "integer" ? "1" : "any";
    }
    input.dataset.response = key;
    if (Object.hasOwn(values, key)) {
      input.value = !choices && port.schema.type === "string" ? values[key] : JSON.stringify(values[key]);
    }
    if (update) input.oninput = () => {
      input.setCustomValidity(update(input.value, key, port.schema) || "");
    };
    else input.disabled = true;
    label.append(input);
    form.append(label);
  }
}
function gateInputDefaults() {
  const inputs = {};
  for (const [name, port] of Object.entries(draft.contract.inputs || {})) {
    const sample = {};
    for (const [field, schema] of Object.entries(port.schema?.properties || {}))
      sample[field] = schema.const ?? schema.enum?.[0] ??
        ({ integer: 0, number: 0, string: "", boolean: false })[schema.type] ?? null;
    inputs[name] = sample;
  }
  return inputs;
}
function initGateCases() {
  const names = Object.keys(draft.contract.inputs || {});
  const first = names[0], second = names[1];
  const firstSchema = draft.contract.inputs[first]?.schema?.properties || {};
  const secondSchema = draft.contract.inputs[second]?.schema?.properties || {};
  if (firstSchema.coverage && secondSchema.critical_issues) {
    gateCases = [
      { name: "Valid quality", inputs: { [first]: { coverage: 92 }, [second]: { critical_issues: 0 } }, expected: "PASSED" },
      { name: "Low coverage", inputs: { [first]: { coverage: 65 }, [second]: { critical_issues: 0 } }, expected: "FAILED" },
      { name: "Critical issue", inputs: { [first]: { coverage: 95 }, [second]: { critical_issues: 2 } }, expected: "FAILED" },
      { name: "Boundary", inputs: { [first]: { coverage: 80 }, [second]: { critical_issues: 0 } }, expected: "FAILED" },
      { name: "Invalid input", inputs: { [first]: {}, [second]: { critical_issues: 0 } }, expected: "TECHNICAL_ERROR" },
    ];
  } else gateCases = [{ name: "Case 1", inputs: gateInputDefaults(), expected: Object.keys(draft.contract.results)[0] || "" }];
}
function renderGateCases() {
  const box = $("gateCases");
  if (!box || !draft) return;
  box.hidden = draft.implementation.type !== "gate";
  box.replaceChildren();
  if (box.hidden) return;
  if (!gateCases.length) initGateCases();
  const header = node("div", undefined, "section-head");
  header.append(node("h3", "Decision test cases"));
  const add = node("button", "＋ Add case");
  add.onclick = () => {
    gateCases.push({ name: "Case " + (gateCases.length + 1), inputs: gateInputDefaults(), expected: Object.keys(draft.contract.results)[0] || "" });
    renderGateCases();
  };
  const runSuite = node("button", "Run test suite", "primary");
  runSuite.id = "runGateSuite";
  runSuite.onclick = () => runGateSuite().catch((error) =>
    message("runMessage", error.message, true),
  );
  header.append(add, runSuite);
  box.append(header);
  for (const [index, item] of gateCases.entries()) {
    const row = node("article", undefined, "gate-case");
    const name = node("input"); name.value = item.name; name.setAttribute("aria-label", "test case name");
    name.oninput = () => { item.name = name.value; };
    row.append(name);
    for (const input of Object.keys(draft.contract.inputs || {})) {
      const label = node("label", input);
      const editor = node("textarea"); editor.rows = 2; editor.value = pretty(item.inputs[input] ?? {});
      editor.setAttribute("aria-label", item.name + " " + input);
      editor.onchange = () => {
        try { item.inputs[input] = JSON.parse(editor.value); }
        catch { message("runMessage", "Enter valid JSON for " + input, true); }
      };
      label.append(editor); row.append(label);
    }
    const expected = node("select");
    for (const result of [...Object.keys(draft.contract.results), "TECHNICAL_ERROR"]) expected.append(new Option(result, result));
    expected.value = item.expected;
    expected.onchange = () => { item.expected = expected.value; };
    row.append(node("label", "Expected result"), expected);
    const remove = node("button", "Remove");
    remove.onclick = () => { gateCases.splice(index, 1); renderGateCases(); };
    row.append(remove);
    if (item.actual) row.append(node("pre", item.actual));
    box.append(row);
  }
}
async function runGateSuite() {
  message("runMessage", "Running cases through the supervised StepRunner.");
  for (const item of gateCases) {
    const created = await api("/api/draft-runs", "POST", {
      definition: draft,
      fixture: { inputs: item.inputs, parameters: fixtureValue.parameters || {} },
      expected_result: item.expected === "TECHNICAL_ERROR" ? null : item.expected,
    });
    let result;
    const deadline = Date.now() + 25000;
    do {
      result = await api("/api/runs/" + created.execution_id);
      if (ending.has(result.status)) break;
      await new Promise((resolve) => setTimeout(resolve, 50));
    } while (Date.now() < deadline);
    if (!ending.has(result.status)) throw Error("Gate test case timed out");
    const passed = item.expected === "TECHNICAL_ERROR" ? result.status === "FAILED" : result.terminal?.result === item.expected;
    item.actual = item.name + ": " + result.status + " · " +
      (result.terminal?.result || result.terminal?.error?.code || "no result") + " · " + (passed ? "PASS" : "MISMATCH");
    if (item === gateCases.at(-1)) {
      run = result; panel = "Result"; drawRun(); attach(created.execution_id);
    }
    renderGateCases();
  }
  message("runMessage", "Test suite completed through the StepRunner.");
}
function drawVersions() {
  const box = $("versionsList");
  if (!box || !draft || !catalog) return;
  const entries = catalog.definitions.filter((item) => item.ref.id === draft.id)
    .sort((a, b) => b.ref.version.localeCompare(a.ref.version));
  box.replaceChildren();
  if (!entries.length) {
    box.append(node("p", "This draft has no published revisions yet.", "muted"));
    return;
  }
  for (const item of entries) {
    const card = node("article", undefined, "version-row");
    const heading = node("div", undefined, "version-heading");
    heading.append(node("strong", item.ref.id + " · " + item.ref.version),
      node("span", item.ref.digest === ref?.digest ? "Selected" : "Published", "badge"));
    card.append(heading);
    card.append(node("small", "Definition " + item.ref.digest));
    card.append(node("small", "Implementation " + (item.implementation_ref?.digest || "legacy unpinned")));
    card.append(node("small", "Package " + (item.package?.package_digest || "not persisted")));
    const actions = node("div", undefined, "actions");
    const inspect = node("button", "Open revision");
    inspect.onclick = () => select(item.definition, item.ref);
    actions.append(inspect);
    if (item.package) {
      const download = node("a", "Export Step Package ↓");
      download.href = "/api/definitions/" + encodeURIComponent(item.ref.id) + "/" +
        encodeURIComponent(item.ref.version) + "/" + item.ref.digest + "/package";
      download.download = item.ref.id + "-" + item.ref.version + ".dfstep";
      const restoreSource = node("button", "Open authoring files");
      restoreSource.onclick = async () => {
        try {
          const info = await api(packageEndpoint(item.ref) + "/authoring");
          select(info.definition, item.ref, authoringState(info));
          setView("build");
        } catch (e) { message("message", e.message, true); }
      };
      actions.append(download, restoreSource);
    }
    card.append(actions);
    box.append(card);
  }
}
function select(d, r = null, author = null) {
  authoring = author;
  selection++;
  revision++;
  pending.clear();
  source?.close();
  source = null;
  streamKey = null;
  run = null;
  events = [];
  humanSegment = null;
  draft = clone(d);
  ref = r;
  visualGateRules = draft.implementation?.type === "gate" ? parseVisualRules(draft) : [];
  gateCases = [];
  panel = "Timeline";
  sessionStorage.removeItem("studio.execution");
  fixtureValue = fixtureFor(d);
  $("expectedOutput").value = "";
  $("fixture").value = pretty(fixtureValue);
  $("scenario").value = "normal";
  scenarioHelp();
  $("validation").textContent = r ? "Published" : "Draft";
  message("message");
  message("runMessage");
  drawCatalog();
  drawDiagram();
  buildFields();
  renderBuilder();
  drawVersions();
  setView("build");
  drawRun();
}
async function refreshCatalog() {
  catalog = await api("/api/catalog");
  drawCatalog();
}
function scenarioHelp() {
  const choice = $("scenario").value;
  $("scenarioHelp").textContent =
    choice === "normal"
      ? "Uses the published definition and its execution policy."
      : choice === "heartbeat_loss"
        ? "The first attempt loses heartbeat. The watchdog uses the published lease timeout."
        : choice === "no_progress"
          ? "Heartbeats continue. The configured progress or hard deadline stops the attempt."
          : "Injects a fault into a real local execution.";
}
function timing() {
  const a = run?.attempts.at(-1),
    active = ["RUNNING", "FINALIZING"].includes(run?.status);
  $("lease").textContent =
    active && a
      ? Math.max(0, Math.ceil(a.lease - Date.now() / 1000)) + " s"
      : "—";
  const deadline =
    run?.status === "WAITING" ? run.wait_deadline : run?.deadline;
  $("deadline").textContent = deadline
    ? new Date(deadline * 1000).toLocaleTimeString()
    : "—";
}
function drawEvidence() {
  const box = $("evidence");
  box.replaceChildren();
  tabs("labTabs", labTabs, panel, (name) => {
    panel = name;
    drawEvidence();
  });
  if (!run) {
    box.append(node("small", "Run a published step to inspect its execution."));
    return;
  }
  if (panel === "Timeline" || panel === "Logs") {
    const list = events.filter(
      (e) => e.channel === (panel === "Logs" ? "log" : "control"),
    );
    if (!list.length)
      box.append(node("small", "No events in this channel yet."));
    for (const e of list) {
      const row = node("div", undefined, "event");
      row.append(
        node("time", new Date(e.time * 1000).toLocaleTimeString()),
        node("strong", e.event_type),
        node("small", e.status + " · " + e.lease_generation),
      );
      box.append(row);
      if (panel === "Logs") box.append(node("pre", pretty(e.data)));
    }
    return;
  }
  if (panel === "Artifacts") {
    let found = false;
    for (const [port, val] of Object.entries(run.terminal?.outputs || {})) {
      const coll = Array.isArray(val);
      for (const [index, ref] of (coll ? val : [val]).entries()) {
        if (ref?.kind !== "artifact") continue;
        found = true;
        const url =
          "/api/runs/" +
          run.id +
          "/artifacts/" +
          encodeURIComponent(port) +
          (coll ? "/" + index : "");
        const a = node("a", "Download " + ref.filename + " ↓");
        a.href = url;
        a.download = ref.filename;
        box.append(a, node("pre", pretty(ref)));
        if (ref.media_type.startsWith("text/")) {
          const pre = node("pre", "Loading preview…");
          box.append(pre);
          fetch(url)
            .then(async (r) => {
              if (!r.ok) throw Error("Artifact integrity check failed");
              return r.text();
            })
            .then((t) => (pre.textContent = t))
            .catch((e) => (pre.textContent = e.message));
        }
      }
    }
    if (!found) box.append(node("small", "No published artifacts."));
    return;
  }
  const data = {
    Result: run.terminal,
    Metrics: {
      ...run.metrics,
      telemetry_drops_runtime: dropped,
      observations: events
        .filter((e) => e.channel === "metric")
        .map((e) => ({ attempt: e.attempt_id, ...e.data })),
    },
    Attempts: run.attempts,
    Manifest: run.manifest,
  }[panel];
  box.append(
    node("pre", data === null ? "Awaiting terminal commit." : pretty(data)),
  );
  if (panel === "Result" && typeof run.expectation_passed === "boolean") {
    box.append(node("p", run.expectation_passed ? "Expected output matched" : "Output differs from expectation",
      run.expectation_passed ? "success" : "error"));
  }
}
function drawRun() {
  if (authoring?.build && run?.status === "SUCCEEDED"
      && run.authoring_archive === authoring.build.archive && run.expectation_passed !== false)
    authoring.test = run.id;
  const a = run?.attempts.at(-1),
    status = run?.status || "IDLE";
  $("runStatus").textContent = status;
  $("runStatus").className =
    "badge " +
    (status === "FAILED"
      ? "error"
      : status === "SUCCEEDED"
        ? "success"
        : "waiting");
  $("cellState").textContent =
    run && ref?.digest !== run.instance.definition_ref.digest
      ? "Draft"
      : status;
  $("attempt").textContent = a?.generation ?? "—";
  $("retries").textContent = run?.retries ?? "—";
  const waiting = status === "WAITING";
  $("human").hidden = !waiting;
  if (waiting && humanSegment !== run.subscription) {
    humanSegment = run.subscription;
    const d = run.draft_definition || catalog.definitions.find(
      (e) => e.ref.digest === run.instance.definition_ref.digest,
    )?.definition;
    if (!d) return;
    $("instructions").textContent =
      d.implementation.instructions +
      " · Assigned to " +
      d.implementation.assignee +
      " · Local role " +
      catalog.actor;
    $("decision").replaceChildren(
      ...Object.keys(d.contract.results).map((v) => new Option(v, v)),
    );
    const fields = {};
    for (const [n, p] of Object.entries(d.contract.outputs)) {
      const k = d.bindings.outputs[n]?.field || n;
      if (p.required)
        fields[k] =
          p.schema.enum?.[0] ??
          {
            string: "",
            number: 0,
            integer: 0,
            boolean: false,
            object: {},
            array: [],
          }[p.schema.type] ??
          null;
    }
    $("responseFields").value = pretty(fields);
    const drawForm = () => {
      let values = {};
      try { values = JSON.parse($("responseFields").value); } catch {}
      renderResponseControls($("humanFields"), d, $("decision").value, (value, key, schema) => {
        try {
          const response = JSON.parse($("responseFields").value);
          if (value === "") delete response[key];
          else response[key] = schema.enum ? JSON.parse(value) : parseFixtureValue(value, schema);
          $("responseFields").value = pretty(response);
          message("runMessage");
        } catch (e) {
          const error = "Enter a valid value for " + key;
          message("runMessage", error, true);
          return error;
        }
      }, values || {});
    };
    $("decision").onchange = drawForm;
    drawForm();
  }
  timing();
  controls();
  drawEvidence();
}
function attach(key) {
  source?.close();
  streamKey = key;
  events = [];
  humanSegment = null;
  sessionStorage.setItem("studio.execution", key);
  const s = (source = new EventSource("/api/runs/" + key + "/events"));
  s.onmessage = (evt) => {
    if (source !== s) return;
    const data = JSON.parse(evt.data);
    run = data.run;
    dropped = data.dropped_telemetry;
    events.push(...data.events);
    $("connection").textContent = "Local runtime";
    catalog.runs = [
      { id: key, status: run.status },
      ...catalog.runs.filter((x) => x.id !== key),
    ];
    drawCatalog();
    drawRun();
  };
  s.onerror = () => {
    if (source === s) $("connection").textContent = "Reconnecting…";
  };
}
async function restore(key) {
  const r = await api("/api/runs/" + key),
    item = catalog.definitions.find(
      (x) => x.ref.digest === r.instance.definition_ref.digest,
    );
  if (item) {
    select(item.definition, item.ref);
    $("fixture").value = pretty({
      inputs: r.manifest.inputs,
      parameters: r.manifest.parameters,
    });
    $("scenario").value = r.manifest.scenario;
    scenarioHelp();
  } else if (r.draft_definition) {
    if (r.authoring_key) {
      const info = await api("/api/authoring/" + r.authoring_key);
      const state = authoringState(info);
      state.key = r.authoring_key;
      state.build = info;
      select(r.draft_definition, null, state);
    } else select(r.draft_definition);
  }
  run = r;
  setView("test");
  drawRun();
  attach(key);
}
action("validate", async () => {
  await flush();
  if (authoring?.build && !authoring.definitionEdited) await api("/api/authoring/" + authoring.key);
  else await api("/api/validate", "POST", draft);
  $("validation").textContent = "Valid";
  message("message", "Definition and port contracts validated.");
});
action("publish", async () => {
  await flush();
  const rev = revision;
  const result = authoring && !authoring.definitionEdited
    ? await api("/api/authoring/publish", "POST", { key: authoring.key, execution_id: authoring.test })
    : authoring?.definitionEdited
      ? await api("/api/authoring/publish-definition", "POST", { definition: draft, base: authoring.base.archive })
      : await api("/api/definitions", "POST", draft);
  await refreshCatalog();
  if (rev === revision) {
    ref = result;
    $("validation").textContent = "Published";
    drawCatalog();
    drawDiagram();
    controls();
    message("message", "Published " + ref.id + " @ " + ref.version);
  }
});
action("create", () => {
  const starter = $("starter").value,
    blank = starter === "blank",
    kind = blank ? "gate" : starter === "code" ? "script" : starter;
  const d = clone(catalog.templates[kind].definition);
  d.id = "custom." + kind + "-" + crypto.randomUUID().slice(0, 8);
  d.metadata.name = "New " + kinds[kind][1] + " step";
  if (blank) {
    d.contract = {
      inputs: {},
      outputs: {},
      parameters: {},
      results: {},
      preconditions: [],
      invariants: [],
    };
    d.bindings = { inputs: {}, outputs: {} };
    d.implementation = {
      type: "gate",
      rules: [],
      hit_policy: "UNIQUE",
      default: "FAILED",
    };
  }
  editor = "Identity";
  if (starter === "code") {
    d.contract = { inputs: {}, outputs: {}, parameters: {}, results: {}, preconditions: [], invariants: [] };
    d.implementation = { type: "script" };
    const text = 'from factory import step\n\n@step(id="math.double", version="1.0.0")\ndef double(value: int) -> int:\n    return value * 2\n';
    select(d, null, authoringState(null, text));
  } else select(d);
});
action("duplicate", async () => {
  await flush();
  if (authoring?.entry && draft.implementation.type === "script") {
    message("message", "Edit the version in the @step decorator, then authorize a new snapshot.");
    return;
  }
  const d = clone(draft),
    v = d.version.split(".");
  v[2] = String(Number(v[2]) + 1);
  d.version = v.join(".");
  select(d, null, authoring ? { ...authoring, definitionEdited: true } : null);
});
action("save", async () => {
  await flush();
  await api("/api/parse", "POST", draft);
  localStorage.setItem("studio.draft", pretty(draft));
  if (authoring) {
    const { cache, test, ...saved } = authoring;
    localStorage.setItem("studio.authoring-draft", pretty(saved));
  } else localStorage.removeItem("studio.authoring-draft");
  message("message", "Draft saved in this browser.");
});
action("load", async () => {
  const text = localStorage.getItem("studio.draft");
  if (!text) throw Error("No saved draft");
  const d = await api("/api/parse", "POST", text, true);
  const saved = localStorage.getItem("studio.authoring-draft");
  select(d, null, saved ? { ...JSON.parse(saved), cache: Object.create(null) } : null);
});
$("import").onclick = () => $("file").click();
$("file").onchange = async () => {
  try {
    const f = $("file").files[0];
    if (!f) return;
    if (f.name.endsWith(".dfstep")) {
      if (f.size > 64 * 1024 * 1024) throw Error("Step Package exceeds 64 MiB");
      const response = await fetch("/api/packages/import", {
        method: "POST",
        headers: { "Content-Type": "application/zip" },
        body: f,
      });
      const imported = await response.json();
      if (!response.ok) throw Error(imported.error?.message || "Package import failed");
      select(imported.definition, null, authoringState(imported));
      setView("build");
      message("message", "Imported as an untrusted draft · " + imported.package_digest +
        " · " + imported.files.length + " files. Operator authorization is still required.");
      return;
    }
    if (f.size > 1048576) throw Error("Definition file exceeds 1 MiB");
    const d = await api("/api/parse", "POST", await f.text(), true);
    if (!d?.metadata || !d?.contract || !d?.implementation)
      throw Error("Expected a Step definition");
    select(d);
    message("message", "Imported as draft.");
  } catch (e) {
    message("message", e.message, true);
  } finally {
    $("file").value = "";
  }
};
action("export", async () => {
  await flush();
  await api("/api/parse", "POST", draft);
  const a = node("a"),
    url = URL.createObjectURL(
      new Blob([pretty(draft)], { type: "application/json" }),
    );
  a.href = url;
  a.download = (draft.id || "step") + ".json";
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
});
action(
  "run",
  async () => {
    const current = selection;
    await flush();
    $("run").disabled = true;
    try {
      const fixture = await api("/api/parse", "POST", $("fixture").value, true);
      fixtureValue = fixture;
      const data = ref
        ? await api("/api/runs", "POST", {
            protocol_version: "1.0", definition_ref: ref, fixture, scenario: $("scenario").value,
          })
        : await api("/api/draft-runs", "POST", {
            ...(authoring && !authoring.definitionEdited ? { key: authoring.key } : { definition: draft }),
            fixture, scenario: $("scenario").value,
            ...(!$("expectedOutputLabel").hidden && $("expectedOutput").value !== "" ? {
              expected_outputs: { result: parseFixtureValue($("expectedOutput").value, draft.contract.outputs.result.schema) },
            } : {}),
          });
      if (current === selection) {
        run = await api("/api/runs/" + data.execution_id);
        message("runMessage", "Execution " + data.execution_id.slice(0, 8));
        panel = "Timeline";
        drawRun();
        attach(data.execution_id);
      }
    } finally {
      controls();
    }
  },
  "runMessage",
);
action(
  "cancel",
  async () => {
    await api("/api/runs/" + run.id + "/cancel", "POST", {
      protocol_version: "1.0",
    });
  },
  "runMessage",
);
for (const [id, view] of [["viewBuild", "build"], ["viewTest", "test"], ["viewVersions", "versions"]])
  $(id).onclick = () => setView(view);
for (const [id, panel] of [["toggleCatalog", "catalog"], ["toggleAnatomy", "anatomy"]]) {
  $(id).onclick = () => {
    const hidden = document.querySelector(".workspace").classList.toggle("hide-" + panel);
    $(id).textContent = (hidden ? "Show " : "Hide ") + panel;
    $(id).setAttribute("aria-pressed", String(hidden));
  };
}
action(
  "respond",
  async () => {
    const invalid = $("humanFields").querySelector(":invalid");
    if (invalid && !invalid.reportValidity()) return;
    const fields = await api(
      "/api/parse",
      "POST",
      $("responseFields").value,
      true,
    );
    await api("/api/signals", "POST", {
      protocol_version: "1.0",
      execution_id: run.id,
      subscription_id: run.subscription,
      signal_id: crypto.randomUUID(),
      result: $("decision").value,
      fields,
    });
  },
  "runMessage",
);
$("search").oninput = drawCatalog;
$("filter").onchange = drawCatalog;
$("scenario").onchange = scenarioHelp;
setInterval(timing, 500);
(async () => {
  try {
    await refreshCatalog();
    const recent = sessionStorage.getItem("studio.execution");
    const t = catalog.templates.agent;
    select(t.definition, t.ref);
    if (recent) await restore(recent);
    $("connection").textContent = "Local runtime";
  } catch (e) {
    message("message", e.message, true);
    $("connection").textContent = "Unavailable";
  }
})();

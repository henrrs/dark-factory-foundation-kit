// Browser acceptance against the actual local service, using Chromium's DevTools protocol.
import assert from "node:assert/strict";
import { execFile, spawn } from "node:child_process";
import { createHash } from "node:crypto";
import { promisify } from "node:util";
import { once } from "node:events";
import {
  mkdtemp,
  mkdir,
  readFile,
  readdir,
  writeFile,
  rm,
  access,
} from "node:fs/promises";
import { tmpdir, homedir } from "node:os";
import { join, resolve } from "node:path";
import { setTimeout as delay } from "node:timers/promises";

const base = process.argv[2];
const python = process.argv[3] || ".venv/bin/python";
const cli = (...args) => promisify(execFile)(python, ["-m", "factory", "step", ...args]);
const contentDigest = (data) => "sha256:" + createHash("sha256").update(data).digest("hex");
const candidates = [
  process.env.CHROMIUM_PATH,
  "/usr/bin/chromium",
  "/usr/bin/google-chrome",
].filter(Boolean);
const cache = join(homedir(), ".cache", "ms-playwright");
for (const name of (await readdir(cache).catch(() => []))
  .filter((n) => /^chromium-\d+$/.test(n))
  .sort()
  .reverse()) {
  candidates.push(
    join(cache, name, "chrome-linux64", "chrome"),
    join(cache, name, "chrome-linux", "chrome"),
  );
}
let browser;
for (const c of candidates) {
  try {
    await access(c);
    browser = c;
    break;
  } catch {}
}
assert.ok(browser, "Set CHROMIUM_PATH to a Chromium executable");
const temp = await mkdtemp(join(tmpdir(), "step-studio-browser-"));
const profile = join(temp, "profile"),
  downloads = join(temp, "downloads");
await mkdir(downloads);
const screenshotDir = process.env.STUDIO_SCREENSHOT_DIR;
if (screenshotDir) await mkdir(resolve(screenshotDir), { recursive: true });
const child = spawn(
  browser,
  [
    "--headless",
    "--no-sandbox",
    "--disable-dev-shm-usage",
    "--disable-background-networking",
    "--no-first-run",
    "--remote-debugging-port=0",
    "--user-data-dir=" + profile,
    "about:blank",
  ],
  { stdio: ["ignore", "ignore", "pipe"], detached: true },
);
let stderr = "",
  spawnError = null,
  childExit = null;
child.stderr.setEncoding("utf8").on("data", (chunk) => {
  stderr = (stderr + chunk).slice(-6000);
});
child.on("error", (error) => {
  spawnError = error;
});
const exited = new Promise((done) =>
  child.once("close", (code, signal) => {
    childExit = { code, signal };
    done(childExit);
  }),
);
const bounded = async (pending, label, timeout = 15000) => {
  let timer;
  try {
    return await Promise.race([
      pending,
      new Promise((_, reject) => {
        timer = setTimeout(() => reject(Error("Timed out: " + label)), timeout);
      }),
    ]);
  } finally {
    clearTimeout(timer);
  }
};
const until = async (fn, why, ms = 25000) => {
  const end = Date.now() + ms;
  while (Date.now() < end) {
    if (spawnError) throw spawnError;
    if (childExit) throw Error("Chromium exited: " + JSON.stringify(childExit));
    const result = await fn();
    if (result) return result;
    await delay(25);
  }
  throw Error("Timed out: " + why);
};
let ws;
let failure;
const cleanupErrors = [];
try {
  const port = await until(async () => {
    const announced = stderr.match(/DevTools listening on ws:\/\/127\.0\.0\.1:(\d+)\//);
    if (announced) return announced[1];
    try {
      return (
        await readFile(join(profile, "DevToolsActivePort"), "utf8")
      ).split("\n")[0];
    } catch {}
  }, "Chromium startup");
  const targets = await (
    await fetch("http://127.0.0.1:" + port + "/json/list", {
      signal: AbortSignal.timeout(10000),
    })
  ).json();
  ws = new WebSocket(
    targets.find((t) => t.type === "page").webSocketDebuggerUrl,
  );
  await bounded(once(ws, "open"), "CDP WebSocket");
  let serial = 0;
  const calls = new Map(),
    errors = [];
  const send = async (method, params = {}) => {
    const id = ++serial;
    try {
      return await bounded(
        new Promise((ok, no) => {
          calls.set(id, { ok, no });
          ws.send(JSON.stringify({ id, method, params }));
        }),
        "CDP " + method,
      );
    } finally {
      calls.delete(id);
    }
  };
  ws.addEventListener("close", () => {
    for (const { no } of calls.values())
      no(Error("Chromium CDP connection closed"));
  });
  ws.onmessage = (evt) => {
    const m = JSON.parse(evt.data);
    if (calls.has(m.id)) {
      const { ok, no } = calls.get(m.id);
      calls.delete(m.id);
      m.error ? no(Error(m.error.message)) : ok(m.result);
    }
    if (m.method === "Runtime.exceptionThrown")
      errors.push(
        m.params.exceptionDetails.exception?.description ||
          m.params.exceptionDetails.text,
      );
    if (m.method === "Page.javascriptDialogOpening")
      send("Page.handleJavaScriptDialog", {
        accept: true,
        promptText: "extra_note",
      }).catch((error) => errors.push(error.message));
  };
  const evaluate = async (expression) => {
    const m = await send("Runtime.evaluate", {
      expression,
      returnByValue: true,
      awaitPromise: true,
      userGesture: true,
    });
    if (m.exceptionDetails)
      throw Error(
        m.exceptionDetails.exception?.description || m.exceptionDetails.text,
      );
    return m.result.value;
  };
  const wait = (expr, why) => until(() => evaluate(expr), why || expr);
  const click = async (selector) => {
    const point = await evaluate(
      "(()=>{const e=document.querySelector(" +
        JSON.stringify(selector) +
        ");e.scrollIntoView({block:'center'});const b=e.getBoundingClientRect();return {x:b.x+b.width/2,y:b.y+b.height/2}})()",
    );
    await send("Input.dispatchMouseEvent", {
      type: "mousePressed",
      button: "left",
      clickCount: 1,
      ...point,
    });
    await send("Input.dispatchMouseEvent", {
      type: "mouseReleased",
      button: "left",
      clickCount: 1,
      ...point,
    });
  };
  const button = (section, label) =>
    evaluate(
      "[...document.querySelectorAll(" +
        JSON.stringify(section + " button") +
        ")].find(b=>b.textContent===" +
        JSON.stringify(label) +
        ").click()",
    );
  const fill = (selector, value) =>
    evaluate(
      "(()=>{const e=document.querySelector(" +
        JSON.stringify(selector) +
        ");e.value=" +
        JSON.stringify(value) +
        ";e.dispatchEvent(new Event('input',{bubbles:true}));e.dispatchEvent(new Event('change',{bubbles:true}));})()",
    );
  const upload = async (path) => {
    const doc = await send("DOM.getDocument");
    const { nodeId } = await send("DOM.querySelector", {
      nodeId: doc.root.nodeId,
      selector: "#file",
    });
    await send("DOM.setFileInputFiles", { nodeId, files: [path] });
  };
  const capture = async (name) => {
    if (!screenshotDir) return;
    const { data } = await send("Page.captureScreenshot", { format: "png", captureBeyondViewport: true });
    await writeFile(join(resolve(screenshotDir), name + ".png"), Buffer.from(data, "base64"));
  };
  await send("Runtime.enable");
  await send("Page.enable");
  await send("DOM.enable");
  await send("Browser.setDownloadBehavior", {
    behavior: "allow",
    downloadPath: downloads,
  });
  await send("Page.navigate", { url: base });
  await wait(
    "document.querySelector('#connection')?.textContent==='Local runtime'",
  );
  assert.equal(await evaluate("document.querySelector('.advanced-editor').open"), false,
    "advanced JSON editor should be collapsed by default");
  const codeAnalysis = await evaluate(
    "fetch('/api/analyze-code',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({source:'def double(value: int) -> int:\\n    return value * 2'})}).then(r=>r.json())",
  );
  assert.equal(codeAnalysis.executed, false);
  assert.deepEqual(codeAnalysis.inputs, [{ name: "value", type: "int" }]);
  const previewMarker = join(temp, "preview-must-not-execute");
  const unsafeSource = `import os\nos.system(${JSON.stringify("touch " + previewMarker)})\ndef double(value: int) -> int:\n    return value * 2`;
  const unsafePreview = await evaluate(
    `fetch('/api/analyze-code',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({source:${JSON.stringify(unsafeSource)}})}).then(async r=>({status:r.status,body:await r.json()}))`,
  );
  assert.equal(unsafePreview.status, 422);
  assert.match(unsafePreview.body.error.message, /top-level code/);
  await assert.rejects(access(previewMarker), { code: "ENOENT" });
  await send("Emulation.setDeviceMetricsOverride", {
    width: 1440,
    height: 1000,
    deviceScaleFactor: 1,
    mobile: false,
  });
  for (const id of [
    "reference.calculate-statistics",
    "reference.transform-csv",
    "reference.generate-report",
    "reference.summarize-document",
    "reference.classify-requirements",
    "reference.review-document",
    "reference.quality-gate",
    "reference.complexity-gate",
  ]) {
    await click(`[data-component="${id}"]`);
    await wait("document.querySelector('#identity').textContent.includes(" + JSON.stringify(id) + ")",
      "reference component in Studio catalog: " + id);
  }
  console.log("PASS M8 Studio catalog inspects all eight published reference Steps");
  let specification;
  for (const kind of ["agent", "script", "human", "gate"]) {
    await click("#viewBuild");
    await fill("#starter", kind);
    await click("#create");
    const id = await evaluate(
      "document.querySelector('[data-field=id]').value",
    );
    await fill('[data-field="metadata.name"]', "Acceptance " + kind);
    assert.equal(
      await evaluate("document.querySelector('#cellName').textContent"),
      "Acceptance " + kind,
    );
    assert.equal(await evaluate("document.querySelector('#builderName').value"), "Acceptance " + kind,
      "specialized Builder fields must reflect advanced contract edits");
    if (kind === "gate") {
      await click(".advanced-editor summary");
      await button("#editorTabs", "Ports");
      await click("[data-add=inputs]");
      await wait(
        "document.querySelector('#inputs').textContent.includes('extra_note')",
      );
      await button("#editorTabs", "Policy");
      await fill('[data-field="policy.graceful_timeout_s"]', "0");
      await button("#editorTabs", "Identity");
    }
    await button(".inspector", "Validate");
    await wait("document.querySelector('#validation').textContent==='Valid' || document.querySelector('#message').classList.contains('error')");
    assert.equal(await evaluate("document.querySelector('#message').classList.contains('error')"), false,
      await evaluate("document.querySelector('#message').textContent"));
    await button(".inspector", "Save draft");
    await wait(
      "document.querySelector('#message').textContent.includes('saved')",
    );
    await evaluate("document.querySelector('#export').click()");
    const file = join(downloads, id + ".json");
    await until(async () => {
      try {
        return JSON.parse(await readFile(file, "utf8")).id === id;
      } catch {
        return false;
      }
    }, "definition download");
    await upload(file);
    await wait(
      "document.querySelector('#message').textContent.includes('Imported')",
    );
    await button(".inspector", "Publish version");
    await wait(
      "document.querySelector('#publication').textContent==='Published'",
    );
    await click("#viewTest");
    await click("#run");
    if (kind === "human") {
      await wait(
        "document.querySelector('#runStatus').textContent==='WAITING'",
      );
      await send("Page.reload");
      await wait(
        "document.querySelector('#runStatus')?.textContent==='WAITING'",
      );
      await fill(
        "#responseFields",
        JSON.stringify({ feedback: "reviewed in browser" }),
      );
      await fill("#decision", "REJECTED");
      await click("#respond");
    }
    await wait(
      "document.querySelector('#runStatus').textContent==='SUCCEEDED'",
      "terminal " + kind,
    );
    await button("#labTabs", "Result");
    const result = JSON.parse(
      await evaluate("document.querySelector('#evidence pre').textContent"),
    );
    assert.equal(
      result.result,
      {
        agent: "GENERATED",
        script: "COMPLETED",
        human: "REJECTED",
        gate: "REJECTED",
      }[kind],
    );
    await button("#labTabs", "Attempts");
    assert.ok(
      await evaluate(
        "document.querySelector('#evidence').textContent.includes('released')",
      ),
    );
    await button("#labTabs", "Metrics");
    await wait(
      "document.querySelector('#evidence').textContent.includes('input_bytes')",
    );
    await button("#labTabs", "Logs");
    if (kind !== "human")
      await wait(
        "document.querySelector('#evidence').textContent.includes('AdapterStarted')",
      );
    if (kind === "agent") {
      specification = result.outputs.specification;
      await button("#labTabs", "Artifacts");
      await wait(
        "document.querySelector('#evidence').textContent.includes('## Acceptance Criteria')",
      );
      await click("#evidence a");
      await until(async () => {
        try {
          return (
            await readFile(join(downloads, "specification.md"), "utf8")
          ).includes("## Overview");
        } catch {}
      }, "artifact download");
      if (process.env.STUDIO_SCREENSHOT) {
        await evaluate("window.scrollTo(0,0)");
        const { data } = await send("Page.captureScreenshot", {
          format: "png",
        });
        await writeFile(
          resolve(process.env.STUDIO_SCREENSHOT),
          Buffer.from(data, "base64"),
        );
      }
    }
    await send("Page.reload");
    await wait(
      "document.querySelector('#runStatus')?.textContent==='SUCCEEDED'",
    );
    assert.ok(
      await evaluate(
        "document.querySelector('#identity').textContent.includes(" +
          JSON.stringify(id) +
          ")",
      ),
    );
    console.log(
      "PASS A19 " +
        kind +
        " create/edit/validate/save/export/import/publish/run/reload · " +
        result.result,
    );
  }
  await fill("#search", "Acceptance");
  assert.equal(
    await evaluate("document.querySelectorAll('#catalog button').length"),
    4,
  );
  await fill("#filter", "gate");
  assert.equal(
    await evaluate("document.querySelectorAll('#catalog button').length"),
    1,
  );
  await fill("#scenario", "missing_output");
  await click("#viewTest");
  await click("#run");
  await wait("document.querySelector('#runStatus').textContent==='FAILED'");
  await button("#labTabs", "Result");
  assert.ok(
    await evaluate(
      "document.querySelector('#evidence').textContent.includes('CONTRACT_INVALID')",
    ),
  );
  await fill("#scenario", "hang");
  await click("#run");
  await wait("document.querySelector('#runStatus').textContent==='RUNNING'");
  await click("#cancel");
  await wait("document.querySelector('#runStatus').textContent==='CANCELLED'");
  await upload(resolve("examples/materialize/inspect.step.json"));
  await wait(
    "document.querySelector('#message').textContent.includes('Imported')",
  );
  await button(".inspector", "Publish version");
  await wait(
    "document.querySelector('#publication').textContent==='Published'",
  );
  await click("#viewTest");
  await fill(
    "#fixture",
    JSON.stringify({ inputs: { specification }, parameters: {} }),
  );
  await click("#run");
  await wait("document.querySelector('#runStatus').textContent==='SUCCEEDED'");
  await button("#labTabs", "Result");
  const inspected = JSON.parse(
    await evaluate("document.querySelector('#evidence pre').textContent"),
  );
  assert.equal(
    inspected.outputs.inspection.size_bytes,
    specification.size_bytes,
  );
  assert.deepEqual(inspected.outputs.inspection.headings, [
    "Overview",
    "Requirements",
    "Acceptance Criteria",
  ]);
  for (const [kind, expected] of [
    ["inventory", "VARIANCE"],
    ["transit", "DIVERT"],
  ]) {
    const folder = "examples/generalized/" + kind;
    await upload(resolve(folder + ".step.json"));
    await wait(
      "document.querySelector('#message').textContent.includes('Imported')",
    );
    await button(".inspector", "Validate");
    await wait("document.querySelector('#validation').textContent==='Valid'");
    await button(".inspector", "Publish version");
    await wait(
      "document.querySelector('#publication').textContent==='Published'",
    );
    await click("#viewTest");
    await fill(
      "#fixture",
      await readFile(resolve(folder + ".fixture.json"), "utf8"),
    );
    await click("#run");
    await wait(
      "document.querySelector('#runStatus').textContent==='SUCCEEDED'",
    );
    await button("#labTabs", "Result");
    const response = JSON.parse(
      await evaluate("document.querySelector('#evidence pre').textContent"),
    );
    assert.equal(response.result, expected);
    await button("#labTabs", "Artifacts");
    const content =
      kind === "inventory"
        ? "LINK-20,9,6,-3"
        : "Lift out of service at Central";
    await wait(
      "document.querySelector('#evidence').textContent.includes(" +
        JSON.stringify(content) +
        ")",
    );
    if (kind === "inventory") {
      await button("#labTabs", "Timeline");
      await wait(
        "document.querySelector('#evidence').textContent.includes('Progress')",
      );
      await button("#labTabs", "Logs");
      await wait(
        "document.querySelector('#evidence').textContent.includes('Reading inventory counts')",
      );
      await button("#labTabs", "Metrics");
      await wait(
        "document.querySelector('#evidence').textContent.includes('inventory_delta')",
      );
      console.log(
        "PASS M6 Chromium displays registered-program progress, log and metric",
      );
    }
    console.log(
      "PASS M5 Chromium registered " +
        kind +
        " · " +
        expected +
        " · artifact preview",
    );
  }
  await fill("#starter", "blank");
  await click("#create");
  await fill('[data-field="metadata.name"]', "Visual Quality Gate");
  await evaluate("document.querySelector('.advanced-editor').open=false");
  await button("#builder", "＋ Add JSON input");
  await fill("#builder .schema-card textarea", '{"coverage":85}');
  await button("#builder", "＋ Add JSON input");
  await fill("#builder .schema-card:last-of-type textarea", '{"critical_issues":0}');
  await button("#builder", "＋ Add rule");
  await fill("#builder input[aria-label='rule comparison value']", "80");
  await evaluate("(()=>{const card=document.querySelector('#builder .rule-card');const selects=card.querySelectorAll('.rule-fields select');selects[2].value='>';selects[2].dispatchEvent(new Event('change',{bubbles:true}));})()");
  await button("#builder", "＋ AND condition");
  await evaluate("(()=>{const rows=document.querySelectorAll('#builder .rule-card .rule-fields');const s=rows[1].querySelectorAll('select');s[1].value='quality_report';s[1].dispatchEvent(new Event('change',{bubbles:true}));})()");
  await evaluate("(()=>{const rows=document.querySelectorAll('#builder .rule-card .rule-fields');const s=rows[1].querySelectorAll('select');s[2].value='critical_issues';s[2].dispatchEvent(new Event('change',{bubbles:true}));s[3].value='==';s[3].dispatchEvent(new Event('change',{bubbles:true}));const v=rows[1].querySelector('input');v.value='0';v.dispatchEvent(new Event('input',{bubbles:true}));})()");
  await fill("#builder input[aria-label='business result']", "PASSED");
  await evaluate("(()=>{const x=[...document.querySelectorAll('#builder label')].find(e=>e.textContent.includes('Otherwise result'))?.querySelector('input');if(x){x.value='FAILED';x.dispatchEvent(new Event('input',{bubbles:true}))}})()");
  await click("#viewTest");
  await wait("document.querySelectorAll('#gateCases .gate-case').length===5","Gate case table");
  await click("#runGateSuite");
  await wait("document.querySelectorAll('#gateCases .gate-case pre').length===5 || document.querySelector('#runMessage').classList.contains('error')","Gate test suite or diagnostic");
  assert.equal(await evaluate("document.querySelector('#runMessage').classList.contains('error')"), false,
    await evaluate("document.querySelector('#runMessage').textContent"));
  assert.equal(await evaluate("document.querySelector('#gateCases').textContent.includes('MISMATCH')"), false);
  await click("#viewBuild");
  const joinSelector = "#builder .rule-card .rule-fields select[aria-label='Combine condition']";
  await fill(joinSelector, "OR");
  assert.match(await evaluate("draft.implementation.rules[0].when"), /\|\|/);
  await click("#viewTest");
  await fill('[data-fixture="inputs.coverage_report"]', '{"coverage":80}');
  await fill('[data-fixture="inputs.quality_report"]', '{"critical_issues":0}');
  await click("#run");
  await wait("run?.terminal?.result==='PASSED'", "OR passes the case that the AND suite rejected");
  console.log("PASS F3 Chromium AND rejects at the threshold while OR accepts the same verified JSON artifacts");
  await click("#viewBuild");
  await fill(joinSelector, "AND");
  await button(".inspector", "Validate");
  await wait("document.querySelector('#validation').textContent==='Valid'");
  await button(".inspector", "Publish version");
  await wait("document.querySelector('#publication').textContent==='Published'");
  await click("#viewVersions");
  await wait("document.querySelector('#versionsList a')!==null","published package export link");
  await click("#viewBuild");
  console.log("PASS M8 Chromium visual Decision Builder · five Gate cases through StepRunner · package export");

  await fill("#starter", "agent");
  await click("#create");
  await fill("#builderName", "Visual document summary");
  await fill("#builderAgent", "m8.reference-agent");
  await fill("#builderPrompt", "Summarize the document provided through the input port.");
  const removePort = (name) => evaluate(
    `[...document.querySelectorAll('.builder-port')].find(row=>row.querySelector('strong').textContent===${JSON.stringify(name)}).querySelector('button').click()`,
  );
  for (const name of ["work_item", "specification", "metadata"]) await removePort(name);
  const addPort = async (direction, name, format, label) => {
    const selector = `[data-port-editor="${direction}"]`;
    await fill(selector + " input", name);
    await fill(selector + " select", format);
    await button(selector, label);
  };
  await addPort("inputs", "document", "artifact:markdown", "＋ Add input");
  await addPort("outputs", "summary", "artifact:markdown", "＋ Add field");
  await fill("#newAction", "COMPLETED");
  await button("#builder", "＋ Add result");
  await button('[data-business-result="GENERATED"]', "Remove GENERATED");
  await capture("studio-final-agent-builder");
  await click("#viewTest");
  await fill('[data-fixture="inputs.document"]', "# Visual draft\n\nA reproducible document to summarize.");
  await click("#run");
  await wait("document.querySelector('#runStatus').textContent==='SUCCEEDED'", "agent authored deliverable");
  await button("#labTabs", "Artifacts");
  await wait("document.querySelector('#evidence').textContent.includes('A reproducible document')", "artifact from new Agent draft");
  await click("#viewBuild");
  await button(".inspector", "Publish version");
  await wait("document.querySelector('#publication').textContent==='Published'");
  console.log("PASS F5 Chromium Agent · selected simulated adapter · authored inputs, prompt, deliverable and result");

  await fill("#starter", "human");
  await click("#create");
  await fill("#builderName", "Visual review interaction");
  await fill("#builderInstructions", "Read the plan and document any changes.");
  await addPort("outputs", "change_note", "string", "＋ Add field");
  await fill("#newAction", "REQUEST_CHANGES");
  await button("#builder", "＋ Add action");
  await evaluate("document.querySelector('[data-business-result=REQUEST_CHANGES] label:last-of-type input').click()");
  await click(".interaction-preview summary");
  await fill('.interaction-preview select[aria-label="Preview action"]', "REQUEST_CHANGES");
  assert.match(await evaluate("document.querySelector('.interaction-preview [data-response=change_note]').parentElement.textContent"), /required/);
  await capture("studio-final-interaction-builder");
  await click("#viewTest");
  await click("#run");
  await wait("document.querySelector('#runStatus').textContent==='WAITING'", "new Human draft suspended");
  await fill("#decision", "REQUEST_CHANGES");
  await fill('[data-response="feedback"]', "I reviewed the plan");
  await fill('[data-response="change_note"]', "Add one example");
  await click("#respond");
  await wait("document.querySelector('#runStatus').textContent==='SUCCEEDED'", "Human draft resumed");
  await button("#labTabs", "Result");
  const interaction = JSON.parse(await evaluate("document.querySelector('#evidence pre').textContent"));
  assert.equal(interaction.result, "REQUEST_CHANGES");
  assert.equal(interaction.outputs.change_note, "Add one example");
  await click("#viewBuild");
  await button(".inspector", "Publish version");
  await wait("document.querySelector('#publication').textContent==='Published'");
  console.log("PASS F5 Chromium Human · custom action and required field · supervised suspend/resume");

  const gateSource = join(temp, "guard.py");
  const gateSourceText = `from factory import Input, Output, Parameter, Result, Rule, gate
guard = gate(
    id="visual.guard", version="1.0.0",
    inputs=[Input("coverage", type=int), Input("critical_issues", type=int), Input("enabled", type=bool)],
    parameters=[Parameter("limit", type=int, default=80)],
    outputs=[Output("checked", type=int, required=False, semantic_type="CheckedCoverage@1", expression="inputs.coverage")],
    rules=[
        Rule("(inputs.coverage > parameters.limit || inputs.critical_issues == 0) && inputs.enabled == true", "PASS"),
        Rule("inputs.enabled == false && inputs.critical_issues == 0", "DISABLED"),
    ],
    default="REJECT",
    results=[Result("PASS", required_outputs=("checked",), postconditions=("outputs.checked >= 0",)),
             Result("DISABLED"), Result("REJECT")],
)
`;
  await writeFile(gateSource, gateSourceText);
  const guardPackage = join(temp, "guard.dfstep");
  await cli("export", gateSource, "--output", guardPackage);
  const guardBytes = await readFile(guardPackage);
  const canonicalGuard = JSON.parse((await cli("inspect-package", guardPackage)).stdout);
  const gateFixture = join(temp, "guard-input.json");
  await writeFile(gateFixture, JSON.stringify({ inputs: { coverage: 80, critical_issues: 0, enabled: true }, parameters: {} }));
  const originalDecision = JSON.parse((await cli("test-package", guardPackage, "--digest", contentDigest(guardBytes),
    "--fixture", gateFixture)).stdout);
  assert.equal(originalDecision.result, "PASS");
  await upload(guardPackage);
  await wait("document.querySelector('#sourceStatus')?.textContent.includes('Awaiting operator')", "untrusted imported Gate");
  const before = await evaluate("structuredClone(draft)");
  await button(".inspector", "Duplicate version");
  await wait("draft.version==='1.0.1'", "editable Gate revision");
  await fill("#builder input[aria-label='rule comparison value']", "parameters.limit");
  const after = await evaluate("structuredClone(draft)");
  assert.deepEqual(after.implementation, before.implementation);
  assert.deepEqual(after.contract, before.contract);
  assert.deepEqual(after.bindings, before.bindings);
  await capture("studio-final-decision-builder");
  await click("#viewTest");
  async function checkDecision(inputs, expected) {
    const previous = await evaluate("run?.id || null");
    for (const [name, value] of Object.entries(inputs)) await fill('[data-fixture="inputs.' + name + '"]', String(value));
    await click("#run");
    await wait(`run?.id!==${JSON.stringify(previous)} && run?.status==='SUCCEEDED'`, "typed Gate decision");
    await button("#labTabs", "Result");
    const terminal = JSON.parse(await evaluate("document.querySelector('#evidence pre').textContent"));
    assert.equal(terminal.result, expected);
    return terminal.outputs;
  }
  assert.deepEqual(await checkDecision({ coverage: 80, critical_issues: 0, enabled: true }, "PASS"), originalDecision.outputs);
  await checkDecision({ coverage: 81, critical_issues: 2, enabled: false }, "REJECT");
  await checkDecision({ coverage: 80, critical_issues: 0, enabled: false }, "DISABLED");
  await checkDecision({ coverage: 80, critical_issues: 1, enabled: true }, "REJECT");
  await click("#viewBuild");
  await button(".inspector", "Publish version");
  await wait("document.querySelector('#publication').textContent==='Published'");
  await click("#viewVersions");
  const guardURL = await evaluate("document.querySelector('#versionsList a').href");
  const newGuard = join(temp, "guard-revision.dfstep");
  const newGuardBytes = Buffer.from(await (await fetch(guardURL)).arrayBuffer());
  await writeFile(newGuard, newGuardBytes);
  const newManifest = JSON.parse((await cli("inspect-package", newGuard)).stdout);
  assert.notEqual(newManifest.package_digest, canonicalGuard.package_digest);
  assert.deepEqual(JSON.parse((await cli("test-package", newGuard, "--digest", contentDigest(newGuardBytes),
    "--fixture", gateFixture)).stdout).outputs, originalDecision.outputs);
  console.log("PASS F3 Chromium SDK Gate round trip · AND/OR, groups, parameter, branches, default and output contracts");
  await click("#viewBuild");
  await fill("#builder input[aria-label='business result']", "CHECKED");
  assert.deepEqual(await evaluate("draft.contract.results.CHECKED"), before.contract.results.PASS);
  await fill("#filter", "");
  await fill("#search", "");
  await fill("#starter", "code");
  await click("#create");
  const typedSource = (factor, version = "1.0.0") =>
    'from factory import step\n\n@step(id="visual.multiply", version="' + version +
    '")\ndef multiply(value: int) -> int:\n    return value * ' + factor + '\n';
  const dataDirectory = await evaluate("catalog.data_directory");
  async function stageSource(text) {
    await fill("#codeSource", text);
    await button("#builder", "Analyze and snapshot");
    await wait("document.querySelector('#sourceCommand')?.textContent.includes('sha256:')", "source awaiting authorization");
    const command = await evaluate("document.querySelector('#sourceCommand').textContent");
    return command.match(/sha256:[a-f0-9]{64}/)[0];
  }
  async function authorize(key) {
    await cli("authorize", key, "--data", dataDirectory);
    await button("#builder", "Check authorization");
    await wait("document.querySelector('#sourceStatus')?.textContent.includes('Built and authorized')", "authorized SDK build");
  }
  async function testMultiplication(expected) {
    await click("#viewTest");
    await fill('[data-fixture="inputs.value"]', "5");
    await fill("#expectedOutput", String(expected));
    await click("#run");
    await wait("document.querySelector('#runStatus').textContent==='SUCCEEDED'", "multiplication succeeded");
    await button("#labTabs", "Result");
    const result = JSON.parse(await evaluate("document.querySelector('#evidence pre').textContent"));
    assert.deepEqual(result.outputs, { result: expected });
    assert.equal(await evaluate("run.expectation_passed"), true);
    await click("#viewBuild");
  }
  const double = await stageSource(typedSource(2));
  assert.match(await evaluate("document.querySelector('#codePreview').textContent"), /value · int.*int/);
  const denied = await evaluate(
    `fetch('/api/draft-runs',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({key:${JSON.stringify(double)},fixture:{inputs:{value:5},parameters:{}}})}).then(r=>r.status)`,
  );
  assert.equal(denied, 403);
  await authorize(double);
  assert.match(await evaluate("document.querySelector('#inputs').textContent"), /value/);
  assert.match(await evaluate("document.querySelector('#outputs').textContent"), /result/);
  await testMultiplication(10);
  await fill("#codeSource", typedSource(3));
  assert.match(await evaluate("document.querySelector('#sourceStatus').textContent"), /Source changed/);
  assert.equal(await evaluate("document.querySelector('#run').disabled"), true);
  assert.equal(await evaluate("document.querySelector('#publish').disabled"), true);
  const triple = await stageSource(typedSource(3));
  assert.notEqual(triple, double);
  await authorize(triple);
  await testMultiplication(15);
  await capture("studio-final-code-builder");
  await button(".inspector", "Publish version");
  await wait("document.querySelector('#publication').textContent==='Published'", "publish tested source");
  await click("#viewVersions");
  const exported = await evaluate("document.querySelector('#versionsList a').href");
  const exportedBytes = Buffer.from(await (await fetch(exported)).arrayBuffer());
  const archive = join(temp, "studio-multiply.dfstep");
  await writeFile(archive, exportedBytes);
  const fixture = join(temp, "multiply.json");
  await writeFile(fixture, JSON.stringify({ inputs: { value: 5 }, parameters: {} }));
  const tested = JSON.parse((await cli("test-package", archive, "--digest", contentDigest(exportedBytes),
    "--fixture", fixture)).stdout);
  assert.deepEqual(tested.outputs, { result: 15 });
  await cli("publish-package", archive, "--data", join(temp, "clean-state"),
    "--registry", join(temp, "clean-operator", "implementations.json"));
  await button("#versionsList", "Open authoring files");
  await wait("document.querySelector('#codeSource')?.value.includes('value * 3')", "recover published source");
  assert.equal(await evaluate("document.querySelector('#codeSource').value"), typedSource(3));
  const sdkPackage = join(temp, "sdk-minimal.dfstep");
  await cli("export", "examples/m7/minimal.py", "--output", sdkPackage);
  await upload(sdkPackage);
  await wait("document.querySelector('#codeSource')?.value.includes('text.strip().lower()')", "restore SDK source");
  const originalExport = await evaluate("document.querySelector('#exportAuthoringPackage').href");
  assert.deepEqual(Buffer.from(await (await fetch(originalExport)).arrayBuffer()), await readFile(sdkPackage));
  await authorize(contentDigest(await readFile(sdkPackage)));
  await click("#viewTest");
  await fill('[data-fixture="inputs.text"]', "  Studio  ");
  await click("#run");
  await wait("document.querySelector('#runStatus').textContent==='SUCCEEDED'", "SDK package ran in Studio");
  await button("#labTabs", "Result");
  assert.deepEqual(JSON.parse(await evaluate("document.querySelector('#evidence pre').textContent")).outputs,
    { result: "studio" });
  await click("#viewBuild");
  await upload(archive);
  await wait("document.querySelector('#codeSource')?.value.includes('value * 3')", "reopen first published revision for editing");
  const nextVersion = await stageSource(typedSource(4, "1.0.1"));
  await authorize(nextVersion);
  await testMultiplication(20);
  await button(".inspector", "Publish version");
  await wait("document.querySelector('#publication').textContent==='Published'", "new revision published");
  assert.deepEqual(Buffer.from(await (await fetch(exported)).arrayBuffer()), exportedBytes);
  console.log("PASS F1/F2/F5 Chromium source 10→15 · approval invalidation · immutable package · SDK and Studio round trips");
  await send("Emulation.setDeviceMetricsOverride", {
    width: 390,
    height: 844,
    deviceScaleFactor: 1,
    mobile: false,
  });
  const overflow = await evaluate(
    "JSON.stringify([...document.querySelectorAll('body *')].filter(e=>e.getClientRects().length&&e.getBoundingClientRect().right>innerWidth+1).map(e=>({tag:e.tagName,id:e.id,class:e.className,right:Math.round(e.getBoundingClientRect().right),width:Math.round(e.getBoundingClientRect().width)})).slice(0,12))",
  );
  assert.deepEqual(JSON.parse(overflow), [], "narrow viewport overflow");
  console.log(
    "PASS A06/A19 browser materialized the published descriptor in a separate Step · responsive viewport",
  );
  assert.deepEqual(errors, []);
  console.log(
    "PASS A19 search/filter, fault injection, cancellation, artifact download, push updates · no browser exceptions",
  );
} catch (error) {
  failure = error;
} finally {
  try {
    ws?.close();
  } catch (error) {
    cleanupErrors.push(error);
  }
  const signalGroup = (signal) => {
    if (!child.pid) return;
    try {
      process.kill(-child.pid, signal);
    } catch (error) {
      if (error.code !== "ESRCH") throw error;
    }
  };
  try {
    signalGroup("SIGTERM");
    try {
      await bounded(exited, "Chromium shutdown", 4000);
    } catch {
      signalGroup("SIGKILL");
      await bounded(exited, "Chromium forced shutdown", 4000);
    }
  } catch (error) {
    cleanupErrors.push(error);
    child.stderr.destroy();
    child.unref();
  }
  try {
    await rm(temp, {
      recursive: true,
      force: true,
      maxRetries: 5,
      retryDelay: 200,
    });
  } catch (error) {
    cleanupErrors.push(error);
  }
}
if (failure || cleanupErrors.length) {
  if (stderr.trim()) console.error("Chromium stderr (tail):\n" + stderr);
  for (const error of cleanupErrors) console.error("Chromium cleanup:", error);
  throw failure || new AggregateError(cleanupErrors, "Chromium cleanup failed");
}

// Draws the robot with three.js; all behaviour comes from the app's Python code running in Pyodide.
import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";

const PYODIDE = "https://cdn.jsdelivr.net/pyodide/v0.27.7/full/";
const FILES = ["__init__.py", "browser.py", "companion.py", "dialogue.py", "gaze.py", "motion.py",
  "pose.py", "scene.py", "assets/manifest.json"];
const DT = 0.02;
const $ = id => document.getElementById(id);
const rad = THREE.MathUtils.degToRad;
const status = text => { $("status").textContent = text; $("status").hidden = !text; };

// ---------- 3D scene ----------
const canvas = $("view");
const renderer = new THREE.WebGLRenderer({ canvas, antialias: true });
renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
renderer.shadowMap.enabled = true;
const scene = new THREE.Scene();
scene.background = new THREE.Color(0xd9d4cc);
const camera = new THREE.PerspectiveCamera(38, 16 / 9, 0.02, 20);
camera.up.set(0, 0, 1);
camera.position.set(1.22, 0, 0.5);
const controls = new OrbitControls(camera, canvas);
controls.target.set(0.06, 0, 0.11);
controls.minDistance = 0.45;
controls.maxDistance = 2.2;
controls.maxPolarAngle = rad(88);
controls.enablePan = false;

scene.add(new THREE.HemisphereLight(0xfff6ea, 0x6b5a4a, 1.5));
const sun = new THREE.DirectionalLight(0xfff0dd, 2.0);
sun.position.set(0.9, 0.7, 1.3);
sun.castShadow = true;
sun.shadow.mapSize.set(2048, 2048);
Object.assign(sun.shadow.camera, { left: -0.8, right: 0.8, top: 0.8, bottom: -0.8 });
sun.shadow.bias = -0.0005;
scene.add(sun);
const floor = new THREE.Mesh(new THREE.CircleGeometry(3, 48), new THREE.MeshStandardMaterial({ color: 0xb7a893 }));
floor.position.z = -0.86;
floor.receiveShadow = true;
scene.add(floor);

const visitor = new THREE.Mesh(new THREE.SphereGeometry(0.028, 24, 16),
  new THREE.MeshStandardMaterial({ color: 0xff8c33, emissive: 0x7a3300 }));
scene.add(visitor);

const groups = { static: new THREE.Group(), yaw: new THREE.Group(), head: new THREE.Group(),
  antR: new THREE.Group(), antL: new THREE.Group() };
groups.head.matrixAutoUpdate = false;
scene.add(groups.static, groups.yaw, groups.head);
let rig, rods = [];

async function loadRobot() {
  rig = await (await fetch("web/rig.json")).json();
  const gltf = await new GLTFLoader().loadAsync("web/scene.glb");
  const meshes = [];
  gltf.scene.updateMatrixWorld(true);
  gltf.scene.traverse(o => { if (o.isMesh) meshes.push(o); });
  for (const mesh of meshes) {
    const name = mesh.name || mesh.parent.name;
    const group = name.split("_")[0];
    mesh.castShadow = mesh.receiveShadow = true;
    if (group !== "static") mesh.material.flatShading = true;  // CAD parts have hard edges
    else mesh.geometry.computeVertexNormals();
    if (group === "antR" || group === "antL") {
      mesh.geometry.translate(...rig[group].anchor.map(v => -v));  // rotate about the joint
    }
    (groups[group] || groups.static).add(mesh);
  }
  for (const key of ["antR", "antL"]) {
    groups[key].position.fromArray(rig[key].anchor);
    groups.head.add(groups[key]);
  }
  const rodMaterial = new THREE.MeshStandardMaterial({ color: 0xc9ced6, metalness: 0.6, roughness: 0.35 });
  rods = rig.rods.map(r => {
    const mesh = new THREE.Mesh(new THREE.CylinderGeometry(0.0028, 0.0028, 1, 10), rodMaterial);
    scene.add(mesh);
    return { mesh, lower: new THREE.Vector3().fromArray(r.lower), upper: new THREE.Vector3().fromArray(r.upper) };
  });
}

const up = new THREE.Vector3(0, 1, 0);
const zAxis = new THREE.Vector3(0, 0, 1);
function draw(pose) {
  // Head pose is relative to the neutral head frame, rotation Rz(yaw) Ry(pitch) Rx(roll).
  const [x, y, z] = rig.head;
  const rotation = new THREE.Matrix4().makeRotationFromEuler(
    new THREE.Euler(rad(pose.roll), rad(pose.pitch), rad(pose.yaw), "ZYX"));
  groups.head.matrix.makeTranslation(x, y, z + pose.z).multiply(rotation)
    .multiply(new THREE.Matrix4().makeTranslation(-x, -y, -z));
  groups.head.matrixWorldNeedsUpdate = true;
  groups.yaw.rotation.z = rad(pose.body);
  for (const [key, angle] of [["antR", pose.right], ["antL", pose.left]]) {
    groups[key].quaternion.setFromAxisAngle(new THREE.Vector3().fromArray(rig[key].axis), -rad(angle));
  }
  for (const rod of rods) {
    const a = rod.lower.clone().applyAxisAngle(zAxis, rad(pose.body));
    const b = rod.upper.clone().applyMatrix4(groups.head.matrix);
    const span = b.clone().sub(a);
    rod.mesh.position.copy(a).addScaledVector(span, 0.5);
    rod.mesh.scale.y = span.length();
    rod.mesh.quaternion.setFromUnitVectors(up, span.normalize());
  }
}

// ---------- behaviour ----------
let brain, visitorYaw = 0, walking = true, clock = 0, pose;

async function loadPython() {
  const script = document.createElement("script");
  script.src = PYODIDE + "pyodide.js";
  await new Promise((ok, fail) => { script.onload = ok; script.onerror = fail; document.head.append(script); });
  const py = await globalThis.loadPyodide({ indexURL: PYODIDE });
  await py.loadPackage("numpy");
  py.FS.mkdirTree("/app/reachy_social/assets");
  for (const file of FILES) {
    const response = await fetch("reachy_social/" + file);
    if (!response.ok) throw new Error("missing " + file);
    py.FS.writeFile("/app/reachy_social/" + file, await response.text());
  }
  py.runPython("import sys; sys.path.insert(0, '/app')\nfrom reachy_social.browser import Playground\nplayground = Playground()");
  brain = py.globals.get("playground");
}

function line(who, words) {
  const p = document.createElement("p"), b = document.createElement("b");
  b.textContent = who + ": ";
  p.append(b, words);
  $("log").append(p);
  $("log").scrollTop = $("log").scrollHeight;
}

function say(text) {
  if (!brain || !text) return;
  const reply = JSON.parse(brain.say(text));
  line("You", text);
  line("Reachy", reply.say);
  if ($("speak").checked && "speechSynthesis" in window) {
    speechSynthesis.cancel();
    speechSynthesis.speak(new SpeechSynthesisUtterance(reply.say));
  }
}

function buildControls() {
  const options = JSON.parse(brain.options());
  for (const name of options.expressions) {
    const button = document.createElement("button");
    button.textContent = name.replace("_", " ");
    button.onclick = () => brain.express(name);
    $("expressions").append(button);
  }
  for (const [value, label] of Object.entries(options.controllers)) $("controller").add(new Option(label, value));
  $("controller").value = "stamped";
  const configure = () => {
    $("latencyOut").textContent = $("latency").value;
    brain.configure($("controller").value, +$("latency").value);
  };
  $("controller").onchange = $("latency").oninput = configure;
  configure();
  for (const chip of document.querySelectorAll("[data-say]")) chip.onclick = () => say(chip.dataset.say);
  $("chat").onsubmit = event => {
    event.preventDefault();
    say($("text").value.trim());
    $("text").value = "";
  };
  $("person").oninput = () => { walking = false; visitorYaw = +$("person").value; };
  $("walk").onclick = () => { walking = true; };
  document.querySelectorAll("[disabled]").forEach(e => e.disabled = false);
}

let last = performance.now(), pending = 0;
function frame(now) {
  requestAnimationFrame(frame);
  const width = canvas.clientWidth, height = canvas.clientHeight;
  if (canvas.width !== Math.round(width * renderer.getPixelRatio())) {
    renderer.setSize(width, height, false);
    camera.aspect = width / height;
    camera.updateProjectionMatrix();
  }
  pending = Math.min(pending + (now - last) / 1000, 0.2);  // do not spiral after a background tab
  last = now;
  while (brain && pending >= DT) {
    pending -= DT;
    clock += DT;
    if (walking) {
      visitorYaw = 34 * Math.sin(2 * Math.PI * 0.09 * clock);
      $("person").value = visitorYaw;
    }
    pose = JSON.parse(brain.step(visitorYaw));
  }
  visitor.position.set(0.55 * Math.cos(rad(visitorYaw)), 0.55 * Math.sin(rad(visitorYaw)), 0.36);
  if (rig && pose) draw(pose);
  controls.update();
  renderer.render(scene, camera);
}

globalThis.reachy = { get pose() { return pose; } };  // handy in the console, used by the page test

(async () => {
  try {
    status("Loading the robot…");
    await loadRobot();
    requestAnimationFrame(frame);
    status("Starting its brain (Python in your browser, a few seconds)…");
    await loadPython();
    buildControls();
    status("");
    say("hello");
  } catch (error) {
    console.error(error);
    status("Could not load: " + error.message);
  }
})();

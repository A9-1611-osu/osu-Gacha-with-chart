// 图池编辑器：行编辑（谱面 ID + 槽位 + mods）、快速添加、保存。交互参考 otdb mappoolForm。
(function () {
  "use strict";

  const VALID_MODS = ["HD", "HR", "DT", "FM", "EZ", "HT", "NC", "FL"];

  const section = document.getElementById("beatmap-section");
  const errorBox = document.getElementById("form-error");
  const submitBtn = document.getElementById("submit-btn");
  const existingEl = document.getElementById("existing-data");
  const existing = existingEl && existingEl.textContent.trim()
    ? JSON.parse(existingEl.textContent)
    : null;

  function csrfToken() {
    const input = document.querySelector("[name=csrfmiddlewaretoken]");
    return input ? input.value : "";
  }

  function showError(message) {
    errorBox.textContent = message || "";
  }

  // 谱面 ID 或链接 → beatmap id（与服务端 parse_beatmap_id 一致）
  function parseBeatmapId(value) {
    const text = (value || "").trim();
    if (!text || text.length > 250) return null;
    let match = null;
    if (/^[1-9]\d*$/.test(text)) match = text;
    else {
      const m =
        /^https:\/\/osu\.ppy\.sh\/(?:beatmaps|b)\/([1-9]\d*)\/?$/.exec(text) ||
        /^https:\/\/osu\.ppy\.sh\/beatmapsets\/[1-9]\d*\/?#(?:osu|taiko|fruits|mania)\/([1-9]\d*)\/?$/.exec(text);
      if (m) match = m[1];
    }
    const id = Number(match);
    return Number.isSafeInteger(id) && id > 0 ? id : null;
  }

  function createRow(prefill) {
    const data = prefill || {};
    const row = document.createElement("div");
    row.className = "editor-row";

    const cover = document.createElement("img");
    cover.className = "editor-cover hidden";
    cover.alt = "";

    const idInput = document.createElement("input");
    idInput.className = "beatmap-id-input";
    idInput.placeholder = "谱面 ID 或链接";
    idInput.value = data.id || "";

    const slotInput = document.createElement("input");
    slotInput.className = "slot-input";
    slotInput.placeholder = "槽位";
    slotInput.maxLength = 12;
    slotInput.value = data.slot || "";

    const modsBox = document.createElement("div");
    modsBox.className = "mods-box";
    const selected = new Set(data.mods || []);
    for (const mod of VALID_MODS) {
      const label = document.createElement("label");
      label.className = "mod-chip-input" + (selected.has(mod) ? " checked" : "");
      const checkbox = document.createElement("input");
      checkbox.type = "checkbox";
      checkbox.value = mod;
      checkbox.checked = selected.has(mod);
      checkbox.addEventListener("change", () => {
        label.classList.toggle("checked", checkbox.checked);
      });
      label.appendChild(checkbox);
      label.appendChild(document.createTextNode(mod));
      modsBox.appendChild(label);
    }

    const removeBtn = document.createElement("button");
    removeBtn.type = "button";
    removeBtn.className = "btn btn-danger btn-square";
    removeBtn.textContent = "−";
    removeBtn.title = "删除此行";
    removeBtn.addEventListener("click", () => row.remove());

    // 填写 bid 后预览谱面封面
    let lookupTimer = null;
    async function preview() {
      const bid = parseBeatmapId(idInput.value);
      if (!bid) {
        cover.classList.add("hidden");
        cover.removeAttribute("src");
        cover.title = "";
        return;
      }
      try {
        const resp = await fetch(`/api/beatmap-lookup/?id=${bid}`);
        const result = await resp.json();
        if (!result.ok || parseBeatmapId(idInput.value) !== bid) return;
        cover.src = `https://assets.ppy.sh/beatmaps/${result.set_id}/covers/cover.jpg`;
        cover.title = `${result.artist} - ${result.title} [${result.difficulty}] ${result.stars.toFixed(2)}★`;
        cover.classList.remove("hidden");
      } catch {
        // 预览失败不影响编辑
      }
    }
    idInput.addEventListener("input", () => {
      window.clearTimeout(lookupTimer);
      lookupTimer = window.setTimeout(preview, 500);
    });
    if (data.id) preview();

    row.append(cover, idInput, slotInput, modsBox, removeBtn);
    section.appendChild(row);
    return { idInput, slotInput, modsBox };
  }

  // 移植自 otdb：按槽位前缀自动勾选 mod（TB 视为 FM）
  function autoPickMods(row, slot) {
    const upper = slot.toUpperCase();
    for (let i = 0; i + 2 <= upper.length; i += 2) {
      let prefix = upper.substring(i, i + 2);
      if (prefix === "TB") prefix = "FM";
      const label = [...row.modsBox.children].find(
        (el) => el.textContent === prefix
      );
      if (label) {
        const checkbox = label.querySelector("input");
        checkbox.checked = true;
        label.classList.add("checked");
      }
    }
  }

  document.getElementById("add-beatmap").addEventListener("click", () => createRow());

  const quickBox = document.getElementById("quick-add");
  document.getElementById("quick-add-toggle").addEventListener("click", () => {
    quickBox.classList.toggle("hidden");
  });
  document.getElementById("quick-add-apply").addEventListener("click", () => {
    const ids = document.getElementById("quick-ids").value.split("\n").map((s) => s.trim()).filter(Boolean);
    const slots = document.getElementById("quick-slots").value.split("\n").map((s) => s.trim()).filter(Boolean);
    if (!ids.length || ids.length !== slots.length) {
      showError("快速添加失败：谱面 ID 和槽位的行数需要一致且不能为空。");
      return;
    }
    showError("");
    for (let i = 0; i < ids.length; i++) {
      const row = createRow({ id: ids[i], slot: slots[i] });
      autoPickMods(row, slots[i]);
    }
    document.getElementById("quick-ids").value = "";
    document.getElementById("quick-slots").value = "";
    quickBox.classList.add("hidden");
  });

  submitBtn.addEventListener("click", async () => {
    showError("");
    const beatmaps = [];
    for (const row of section.querySelectorAll(".editor-row")) {
      const id = row.querySelector(".beatmap-id-input").value.trim();
      const slot = row.querySelector(".slot-input").value.trim();
      if (!id && !slot) continue; // 跳过空白行
      const mods = [...row.querySelectorAll(".mods-box input:checked")].map((c) => c.value);
      beatmaps.push({ id, slot, mods });
    }
    const payload = {
      id: existing ? existing.id : undefined,
      name: document.getElementById("name-input").value.trim(),
      description: document.getElementById("description-input").value.trim(),
      beatmaps,
    };
    submitBtn.disabled = true;
    submitBtn.textContent = "保存中…";
    try {
      const resp = await fetch("/api/mappools/save/", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": csrfToken(),
        },
        body: JSON.stringify(payload),
      });
      const data = await resp.json();
      if (data.ok) {
        window.location.href = `/mappools/${data.id}/`;
      } else {
        showError(data.error || "保存失败。");
        submitBtn.disabled = false;
        submitBtn.textContent = "保存图池";
      }
    } catch {
      showError("网络错误，保存失败。");
      submitBtn.disabled = false;
      submitBtn.textContent = "保存图池";
    }
  });

  if (existing) {
    document.getElementById("name-input").value = existing.name;
    document.getElementById("description-input").value = existing.description;
    for (const b of existing.beatmaps) createRow(b);
  } else {
    createRow();
  }
})();

// 图池详情页：槽位/SR 配色、按 mods 调整属性（公式移植自 otdb）、收藏/推荐/删除、评价弹窗、备注内联编辑。
(function () {
  "use strict";

  function getSlotColor(slot) {
    switch (slot.substring(0, 2).toUpperCase()) {
      case "NM": return "#4285f4";
      case "HD": return "#fbbc04";
      case "HR": return "#f24141";
      case "DT": return "#7b68ff";
      case "FM": return "#27d8cb";
      case "TB": return "#b24314";
      case "EZ": return "#1ed31d";
      default: return "#ffffff";
    }
  }

  // 移植自 otdb util.ts：星数 → 难度渐变色
  function getStarRatingColor(rating) {
    const ratingRange = [0.1, 1.25, 2, 2.5, 3.3, 4.2, 4.9, 5.8, 6.7, 7.7, 9];
    const colorRange = [
      [66, 144, 251], [79, 192, 255], [79, 255, 213], [124, 255, 79],
      [246, 240, 92], [255, 128, 104], [255, 78, 111], [198, 69, 184],
      [101, 99, 222], [24, 21, 142], [0, 0, 0],
    ];
    const gamma = 2.2;
    const hex = (n) => (n < 16 ? "0" : "") + n.toString(16);
    const exponential = (a, b, y) => {
      a = Math.pow(a, y);
      b = Math.pow(b, y) - a;
      y = 1 / y;
      return (t) => Math.pow(a + t * b, y);
    };
    if (rating < 0.1) return "#AAAAAA";
    if (rating >= 9) return "#000000";
    for (let i = 1; i < ratingRange.length; i++) {
      if (rating < ratingRange[i]) {
        const r = exponential(colorRange[i - 1][0], colorRange[i][0], gamma);
        const g = exponential(colorRange[i - 1][1], colorRange[i][1], gamma);
        const b = exponential(colorRange[i - 1][2], colorRange[i][2], gamma);
        const t = (rating - ratingRange[i - 1]) / (ratingRange[i] - ratingRange[i - 1]);
        return "#" + hex(Math.round(r(t))) + hex(Math.round(g(t))) + hex(Math.round(b(t)));
      }
    }
    return "#000000";
  }

  const arToMs = (ar) => 1200 + ((ar >= 5 ? 750 : 600) * (5 - ar)) / 5;
  const msToAr = (ms) => 5 - ((ms - 1200) / (ms <= 1200 ? 750 : 600)) * 5;
  const odToMs = (od) => 80 - 6 * od;
  const msToOd = (ms) => (80 - ms) / 6;

  // 移植自 otdb mappool.ts：按 mods 调整 CS/HP/OD/AR/BPM/时长
  function getRealAttributes(card) {
    const mods = (card.dataset.mods || "").split(",").filter(Boolean);
    let cs = parseFloat(card.dataset.cs) || 0;
    let hp = parseFloat(card.dataset.hp) || 0;
    let od = parseFloat(card.dataset.od) || 0;
    let ar = parseFloat(card.dataset.ar) || 0;
    let length = parseFloat(card.dataset.length) || 0;
    let bpm = parseFloat(card.dataset.bpm) || 0;
    let maxAr = 10, maxOd = 10;

    if (mods.includes("HR")) {
      cs = Math.min(cs * 1.3, 10);
      hp = Math.min(hp * 1.4, 10);
      od = Math.min(od * 1.4, 10);
      ar = Math.min(ar * 1.4, 10);
    } else if (mods.includes("EZ")) {
      cs *= 0.5; hp *= 0.5; od *= 0.5; ar *= 0.5;
    }
    if (mods.includes("DT") || mods.includes("NC")) {
      ar = msToAr((arToMs(ar) * 2) / 3);
      od = msToOd((odToMs(od) * 2) / 3);
      maxAr = 11; maxOd = 11.11;
      length *= 2 / 3;
      bpm *= 1.5;
    } else if (mods.includes("HT")) {
      ar = msToAr((arToMs(ar) * 4) / 3);
      od = msToOd((odToMs(od) * 4) / 3);
      maxAr = 9; maxOd = 8.89;
      length *= 4 / 3;
      bpm *= 0.75;
    }
    const round1 = (v) => Math.round(v * 10) / 10;
    return {
      cs: { value: round1(cs), percentage: (cs / 10) * 100 },
      hp: { value: round1(hp), percentage: (hp / 10) * 100 },
      od: { value: round1(od), percentage: (od / maxOd) * 100 },
      ar: { value: round1(ar), percentage: (ar / maxAr) * 100 },
      length: Math.floor(length),
      bpm: Math.floor(bpm),
    };
  }

  function formatLength(seconds) {
    const whole = Math.floor(seconds);
    return Math.floor(whole / 60) + ":" + String(whole % 60).padStart(2, "0");
  }

  function csrfToken() {
    const input = document.querySelector("[name=csrfmiddlewaretoken]");
    return input ? input.value : "";
  }

  async function postJson(url, payload) {
    const resp = await fetch(url, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-CSRFToken": csrfToken(),
      },
      body: payload === undefined ? undefined : JSON.stringify(payload),
    });
    return resp.json();
  }

  const container = document.getElementById("mappool-container");
  const poolId = container ? container.dataset.poolId : null;
  const isOwner = container && container.dataset.isOwner === "1";

  // ---- 卡片配色与属性条 ----
  document.querySelectorAll(".beatmap-card").forEach((card) => {
    const slot = card.dataset.slot || "";
    const sr = parseFloat(card.dataset.sr) || 0;
    const slotColor = getSlotColor(slot);
    const ratingColor = getStarRatingColor(sr);
    card.querySelector(".top-bar").style.backgroundImage =
      `linear-gradient(to left, ${ratingColor} 150px, ${slotColor} 150px, ${slotColor})`;
    card.querySelector(".beatmap-body").style.backgroundImage =
      `linear-gradient(to left, ${ratingColor}33 150px, transparent 150px, transparent)`;
    card.querySelector(".beatmap-cover-fade").style.backgroundImage =
      `linear-gradient(to right, ${slotColor}cc, transparent 65%)`;

    const attrs = getRealAttributes(card);
    const set = (name, label, percentage) => {
      card.querySelector(`.attr-${name}`).textContent = label;
      if (percentage !== undefined) {
        card.querySelector(`.bar-${name}`).style.width = `${Math.min(percentage, 100)}%`;
      }
    };
    set("cs", `CS ${attrs.cs.value}`, attrs.cs.percentage);
    set("hp", `HP ${attrs.hp.value}`, attrs.hp.percentage);
    set("od", `OD ${attrs.od.value}`, attrs.od.percentage);
    set("ar", `AR ${attrs.ar.value}`, attrs.ar.percentage);
    set("length", `Length ${formatLength(attrs.length)} · BPM ${attrs.bpm}`);
  });

  // ---- 收藏 ----
  const favoriteBtn = document.getElementById("favorite-btn");
  if (favoriteBtn) {
    favoriteBtn.addEventListener("click", async () => {
      favoriteBtn.disabled = true;
      try {
        const data = await postJson(`/api/mappools/${favoriteBtn.dataset.poolId}/favorite/`);
        if (data.ok) {
          favoriteBtn.classList.toggle("favorited", data.favorited);
          document.getElementById("favorite-count").textContent = data.count;
        }
      } finally {
        favoriteBtn.disabled = false;
      }
    });
  }

  // ---- 推荐 ----
  const recommendBtn = document.getElementById("recommend-btn");
  if (recommendBtn) {
    recommendBtn.addEventListener("click", async () => {
      recommendBtn.disabled = true;
      try {
        const data = await postJson(`/api/mappools/${recommendBtn.dataset.poolId}/recommend/`);
        if (data.ok) {
          recommendBtn.classList.toggle("recommended", data.recommended);
          document.getElementById("recommend-count").textContent = data.count;
          const list = document.getElementById("recommender-list");
          document.getElementById("recommender-names").textContent = data.users.join("、");
          list.hidden = data.count === 0;
        }
      } finally {
        recommendBtn.disabled = false;
      }
    });
  }

  // ---- 删除 ----
  const deleteBtn = document.getElementById("delete-btn");
  if (deleteBtn) {
    deleteBtn.addEventListener("click", async () => {
      if (!window.confirm("确定删除这个图池吗？此操作不可恢复。")) return;
      const data = await postJson(`/api/mappools/${deleteBtn.dataset.poolId}/delete/`);
      if (data.ok) window.location.href = "/";
      else window.alert(data.error || "删除失败。");
    });
  }

  // ---- 评价弹窗 ----
  const reviewsEl = document.getElementById("reviews-data");
  const reviewsData = reviewsEl ? JSON.parse(reviewsEl.textContent) : {};
  const modal = document.getElementById("review-modal");
  let currentSlot = null;

  function renderReviews(slot) {
    const box = document.getElementById("modal-reviews");
    const list = reviewsData[slot] || [];
    box.innerHTML = "";
    if (!list.length) {
      box.innerHTML = '<p class="muted small">还没有评价，来抢沙发。</p>';
      return;
    }
    for (const review of list) {
      const item = document.createElement("div");
      item.className = "review-item";
      const head = document.createElement("p");
      head.className = "review-head";
      head.textContent = `${review.user} · ${"★".repeat(review.score)}${"☆".repeat(5 - review.score)} · ${review.time}`;
      const body = document.createElement("p");
      body.className = "review-body";
      body.textContent = review.reason;
      item.append(head, body);
      box.appendChild(item);
    }
  }

  function openModal(card) {
    currentSlot = card.dataset.slot;
    document.getElementById("modal-slot").textContent = currentSlot;
    document.getElementById("modal-sr").textContent =
      `${parseFloat(card.dataset.sr).toFixed(2)}★ [${card.dataset.difficulty}]`;
    document.getElementById("modal-title").textContent = card.dataset.title;
    document.getElementById("modal-artist").textContent = card.dataset.artist;
    document.getElementById("modal-mapper").textContent =
      `by ${card.dataset.mapper} · BID ${card.dataset.beatmapId}`;
    document.getElementById("modal-cover").src =
      `https://assets.ppy.sh/beatmaps/${card.dataset.setId}/covers/cover.jpg`;
    document.getElementById("review-error").textContent = "";
    const form = document.getElementById("review-form");
    if (form) {
      const mine = (reviewsData[currentSlot] || []).find((r) => r.mine);
      form.querySelectorAll("input[name=score]").forEach((radio) => {
        radio.checked = mine !== undefined && Number(radio.value) === mine.score;
      });
      document.getElementById("review-reason").value = mine ? mine.reason : "";
    }
    renderReviews(currentSlot);
    modal.classList.remove("hidden");
  }

  document.querySelectorAll(".review-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const card = btn.closest(".beatmap-card");
      if (card) openModal(card);
    });
  });

  function closeModal() {
    modal.classList.add("hidden");
    currentSlot = null;
  }
  modal.querySelector(".modal-close").addEventListener("click", closeModal);
  modal.querySelector(".modal-backdrop").addEventListener("click", closeModal);
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && !modal.classList.contains("hidden")) closeModal();
  });

  const reviewForm = document.getElementById("review-form");
  if (reviewForm) {
    reviewForm.addEventListener("submit", async (event) => {
      event.preventDefault();
      const score = reviewForm.querySelector("input[name=score]:checked");
      const reason = document.getElementById("review-reason").value.trim();
      const errorBox = document.getElementById("review-error");
      if (!score) {
        errorBox.textContent = "请选择 1-5 分。";
        return;
      }
      if (!reason || reason.length > 100) {
        errorBox.textContent = "请填写 1-100 字的评分理由。";
        return;
      }
      errorBox.textContent = "";
      const data = await postJson(`/api/mappools/${poolId}/reviews/`, {
        slot: currentSlot,
        score: Number(score.value),
        reason,
      });
      if (!data.ok) {
        errorBox.textContent = data.error || "提交失败。";
        return;
      }
      const list = reviewsData[currentSlot] || [];
      const existing = list.findIndex((r) => r.mine);
      const entry = { ...data.review, mine: true };
      if (existing >= 0) list[existing] = entry;
      else list.unshift(entry);
      reviewsData[currentSlot] = list;
      renderReviews(currentSlot);
    });
  }

  // ---- 上传者备注内联编辑 ----
  if (isOwner) {
    document.querySelectorAll(".beatmap-note").forEach((noteBox) => {
      noteBox.classList.add("editable");
      noteBox.addEventListener("click", () => {
        if (noteBox.querySelector("input")) return;
        const textEl = noteBox.querySelector(".note-text");
        const oldValue = textEl.textContent;
        const input = document.createElement("input");
        input.maxLength = 20;
        input.value = oldValue;
        input.placeholder = "备注（20 字内）";
        noteBox.classList.add("editing");
        textEl.replaceWith(input);
        input.focus();
        let done = false;
        const finish = async (save) => {
          if (done) return;
          done = true;
          const value = save ? input.value.trim() : oldValue;
          if (save && value !== oldValue) {
            const data = await postJson(`/api/mappools/${poolId}/note/`, {
              slot: noteBox.dataset.slot,
              note: value,
            });
            if (!data.ok) window.alert(data.error || "保存备注失败。");
          }
          const span = document.createElement("span");
          span.className = "note-text";
          span.textContent = value;
          input.replaceWith(span);
          noteBox.classList.remove("editing");
        };
        input.addEventListener("keydown", (event) => {
          if (event.key === "Enter") finish(true);
          else if (event.key === "Escape") finish(false);
        });
        input.addEventListener("blur", () => finish(true));
      });
    });
  }
})();

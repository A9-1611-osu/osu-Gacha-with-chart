// 抽卡页交互：购买即开包（单抽/十连）、打开背包卡包、领任务、定制卡。
(function () {
  "use strict";

  const RARITY = {
    1: ["N", "#9a9ba6"],
    2: ["R", "#4285f4"],
    3: ["SR", "#b243f2"],
    4: ["SSR", "#f2b243"],
    5: ["UR", "#ff4757"],
  };

  function csrfToken() {
    const input = document.querySelector("[name=csrfmiddlewaretoken]");
    return input ? input.value : "";
  }

  async function postJson(url, payload) {
    const resp = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-CSRFToken": csrfToken() },
      body: JSON.stringify(payload),
    });
    return resp.json();
  }

  function updateCoins(coins) {
    document.querySelectorAll("#coin-count, .coin-display").forEach((el) => {
      el.textContent = el.classList.contains("coin-display") ? `🪙 ${coins}` : coins;
    });
  }

  function updateCardCoins(cardCoins) {
    if (cardCoins === undefined) return;
    document.querySelectorAll("#card-coin-count, .card-coin-display").forEach((el) => {
      el.textContent = el.classList.contains("card-coin-display")
        ? `◈ ${cardCoins}`
        : cardCoins;
    });
  }

  function updatePity(pullsSinceSr) {
    const pity = document.getElementById("pity-remaining");
    if (pity && pullsSinceSr !== undefined) pity.textContent = String(50 - pullsSinceSr);
  }

  function showError(message) {
    const box = document.getElementById("gacha-error") || document.getElementById("task-error");
    if (box) box.textContent = message;
  }

  function renderCards(cards) {
    const result = document.getElementById("draw-result");
    const box = document.getElementById("drawn-cards");
    if (!result || !box) return;
    box.innerHTML = "";
    for (const c of cards) {
      const [rarityName, rarityColor] = RARITY[c.rarity] || RARITY[1];
      const el = document.createElement("div");
      el.className = "card-face card-reveal";
      el.style.borderColor = rarityColor;
      el.innerHTML =
        (c.avatar_url
          ? `<img class="card-avatar" src="${c.avatar_url}" alt="" loading="lazy">`
          : "") +
        `<p class="card-rarity" style="color: ${rarityColor}"></p>` +
        `<p class="card-name"></p><p class="card-desc"></p>`;
      el.querySelector(".card-rarity").textContent = rarityName;
      el.querySelector(".card-name").textContent = c.name;
      el.querySelector(".card-desc").textContent = c.description;
      if (c.converted) {
        el.classList.add("card-converted");
        const tag = document.createElement("p");
        tag.className = "card-convert-tag";
        tag.textContent = c.gain > 0 ? `重复 → ◈ ${c.gain}` : "重复";
        el.appendChild(tag);
      }
      box.appendChild(el);
    }
    result.classList.remove("hidden");
    result.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }

  // 购买卡包（自动打开）/ 打开背包卡包
  function bindDrawButtons(selector, url, reloadAfter) {
    document.querySelectorAll(selector).forEach((btn) => {
      btn.addEventListener("click", async () => {
        btn.disabled = true;
        try {
          const data = await postJson(url, {
            pack_id: Number(btn.dataset.packId),
            count: Number(btn.dataset.count || 1),
          });
          if (!data.ok) {
            showError(data.error || "操作失败。");
            btn.disabled = false;
            return;
          }
          showError("");
          if (data.coins !== undefined) updateCoins(data.coins);
          updateCardCoins(data.card_coins);
          updatePity(data.pulls_since_sr);
          renderCards(data.cards);
          // 背包开包后刷新以更新剩余数量
          if (reloadAfter) window.setTimeout(() => window.location.reload(), 3000);
        } catch {
          showError("网络错误。");
          btn.disabled = false;
        }
      });
    });
  }
  bindDrawButtons(".buy-pack-btn", "/api/gacha/buy/", false);
  bindDrawButtons(".open-pack-btn", "/api/gacha/open/", true);

  // 定制卡
  const customBtn = document.getElementById("custom-card-btn");
  if (customBtn) {
    customBtn.addEventListener("click", async () => {
      const errorBox = document.getElementById("custom-error");
      errorBox.textContent = "";
      customBtn.disabled = true;
      try {
        const data = await postJson("/api/gacha/custom/", {
          name: document.getElementById("custom-name").value.trim(),
          description: document.getElementById("custom-desc").value.trim(),
        });
        if (data.ok) {
          updateCoins(data.coins);
          errorBox.textContent = "";
          window.alert(`定制成功，「${data.card}」已加入我的卡片。`);
          document.getElementById("custom-name").value = "";
          document.getElementById("custom-desc").value = "";
        } else {
          errorBox.textContent = data.error || "定制失败。";
        }
      } finally {
        customBtn.disabled = false;
      }
    });
  }

  // 任务：领取奖励
  document.querySelectorAll(".claim-btn").forEach((btn) => {
    btn.addEventListener("click", async () => {
      btn.disabled = true;
      const data = await postJson("/api/gacha/claim/", { task_key: btn.dataset.taskKey });
      if (data.ok) {
        updateCoins(data.coins);
        btn.textContent = `已领取 +${data.reward}`;
      } else {
        showError(data.error || "领取失败。");
        btn.disabled = false;
      }
    });
  });
})();

// 抽卡 / 商城 / 任务页的交互：买包、开包、领任务、定制卡。
(function () {
  "use strict";

  const RARITY = { 1: ["N", "#9a9ba6"], 2: ["R", "#4285f4"], 3: ["SR", "#b243f2"], 4: ["SSR", "#f2b243"] };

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

  // 商城：购买卡包
  document.querySelectorAll(".buy-pack-btn").forEach((btn) => {
    btn.addEventListener("click", async () => {
      btn.disabled = true;
      const errorBox = document.getElementById("shop-error");
      try {
        const data = await postJson("/api/gacha/buy/", { pack_id: Number(btn.dataset.packId) });
        if (data.ok) {
          updateCoins(data.coins);
          btn.textContent = "已购入卡包";
          window.setTimeout(() => { btn.textContent = "购买"; btn.disabled = false; }, 1200);
          errorBox.textContent = "";
        } else {
          errorBox.textContent = data.error || "购买失败。";
          btn.disabled = false;
        }
      } catch {
        errorBox.textContent = "网络错误。";
        btn.disabled = false;
      }
    });
  });

  // 商城：定制卡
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

  // 抽卡：打开卡包
  document.querySelectorAll(".open-pack-btn").forEach((btn) => {
    btn.addEventListener("click", async () => {
      btn.disabled = true;
      const data = await postJson("/api/gacha/open/", {
        user_pack_id: Number(btn.dataset.userPackId),
      });
      if (!data.ok) {
        window.alert(data.error || "打开失败。");
        btn.disabled = false;
        return;
      }
      const [rarityName, rarityColor] = RARITY[data.card.rarity] || RARITY[1];
      const result = document.getElementById("draw-result");
      const card = document.getElementById("drawn-card");
      card.style.borderColor = rarityColor;
      card.querySelector(".card-rarity").textContent = rarityName;
      card.querySelector(".card-rarity").style.color = rarityColor;
      card.querySelector(".card-name").textContent = data.card.name;
      card.querySelector(".card-desc").textContent = data.card.description;
      result.classList.remove("hidden");
      card.classList.remove("card-reveal");
      void card.offsetWidth; // 重启动画
      card.classList.add("card-reveal");
      // 刷新页面以更新剩余卡包列表
      window.setTimeout(() => window.location.reload(), 2000);
    });
  });

  // 任务：领取奖励
  document.querySelectorAll(".claim-btn").forEach((btn) => {
    btn.addEventListener("click", async () => {
      btn.disabled = true;
      const errorBox = document.getElementById("task-error");
      const data = await postJson("/api/gacha/claim/", { task_key: btn.dataset.taskKey });
      if (data.ok) {
        updateCoins(data.coins);
        btn.textContent = `已领取 +${data.reward}`;
      } else {
        errorBox.textContent = data.error || "领取失败。";
        btn.disabled = false;
      }
    });
  });
})();

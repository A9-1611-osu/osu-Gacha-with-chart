// 管理控制台：发放已有卡 / 创建卡 / 发放货币。
(function () {
  "use strict";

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

  function report(data) {
    document.getElementById("console-error").textContent = data.ok ? "" : data.error || "操作失败。";
    document.getElementById("console-ok").textContent = data.ok ? data.detail || "完成。" : "";
  }

  async function run(btn, url, payload) {
    btn.disabled = true;
    try {
      report(await postJson(url, payload));
    } catch {
      report({ ok: false, error: "网络错误。" });
    } finally {
      btn.disabled = false;
    }
  }

  document.getElementById("grant-card-btn").addEventListener("click", (ev) => {
    run(ev.target, "/api/admin/grant-card/", {
      username: document.getElementById("grant-username").value.trim(),
      card_id: Number(document.getElementById("grant-card").value),
    });
  });

  document.querySelectorAll("[name=create-mode]").forEach((radio) => {
    radio.addEventListener("change", () => {
      const toUser = document.querySelector("[name=create-mode]:checked").value === "user";
      document.getElementById("create-target-field").classList.toggle("hidden", !toUser);
    });
  });

  document.getElementById("create-card-btn").addEventListener("click", (ev) => {
    const toPool = document.querySelector("[name=create-mode]:checked").value === "pool";
    run(ev.target, "/api/admin/create-card/", {
      name: document.getElementById("create-name").value.trim(),
      description: document.getElementById("create-desc").value.trim(),
      rarity: Number(document.getElementById("create-rarity").value),
      to_pool: toPool,
      username: document.getElementById("create-username").value.trim(),
    });
  });

  document.getElementById("give-coins-btn").addEventListener("click", (ev) => {
    run(ev.target, "/api/admin/give-coins/", {
      username: document.getElementById("coins-username").value.trim(),
      amount: Number(document.getElementById("coins-amount").value),
    });
  });

  document.getElementById("create-chart-btn").addEventListener("click", (ev) => {
    const ids = document.getElementById("chart-pool-ids").value
      .split(",").map((s) => Number(s.trim())).filter((n) => n > 0);
    run(ev.target, "/api/admin/charts/create/", {
      name: document.getElementById("chart-name").value.trim(),
      start_date: document.getElementById("chart-start").value,
      end_date: document.getElementById("chart-end").value,
      pool_ids: ids,
    });
  });

  document.querySelectorAll(".settle-chart-btn").forEach((btn) => {
    btn.addEventListener("click", async () => {
      if (!window.confirm("确认结算？结算后按当前分数排名发奖，且不可再提交成绩。")) return;
      await run(btn, `/api/admin/charts/${btn.dataset.chartId}/settle/`, {});
      window.location.reload();
    });
  });
})();

const inrFormatter = new Intl.NumberFormat("en-IN", {
  style: "currency",
  currency: "INR",
  maximumFractionDigits: 2,
});

function formatInrTooltip(value) {
  return inrFormatter.format(Number(value || 0));
}

document.addEventListener("DOMContentLoaded", () => {
  if (window.lucide) {
    window.lucide.createIcons();
  }

  const mobileMenu = document.getElementById("mobile-nav-drawer");
  const mobileToggle = document.getElementById("mobile-nav-toggle");

  if (mobileToggle && mobileMenu) {
    mobileToggle.addEventListener("click", () => {
      const hidden = mobileMenu.classList.toggle("hidden");
      mobileToggle.setAttribute("aria-expanded", hidden ? "false" : "true");
    });
  }

  const userMenuBtn = document.getElementById("user-menu-toggle");
  const userMenuPanel = document.getElementById("user-menu-panel");
  if (userMenuBtn && userMenuPanel) {
    userMenuBtn.addEventListener("click", (event) => {
      event.stopPropagation();
      const hidden = userMenuPanel.classList.toggle("hidden");
      userMenuBtn.setAttribute("aria-expanded", hidden ? "false" : "true");
    });
    document.addEventListener("click", (event) => {
      if (!userMenuPanel.classList.contains("hidden") && !userMenuPanel.contains(event.target)) {
        userMenuPanel.classList.add("hidden");
        userMenuBtn.setAttribute("aria-expanded", "false");
      }
    });
  }

  const dialog = document.getElementById("confirm-delete-dialog");
  const deleteForm = document.getElementById("confirm-delete-form");
  const deleteMessage = document.getElementById("confirm-delete-message");
  const cancelBtn = document.getElementById("confirm-delete-cancel");

  if (cancelBtn && dialog) {
    cancelBtn.addEventListener("click", () => dialog.close());
  }

  const toggleScheduleBtn = document.getElementById("toggle-schedule-rows");
  if (toggleScheduleBtn) {
    toggleScheduleBtn.addEventListener("click", () => {
      const extras = document.querySelectorAll("[data-extra-schedule-row]");
      const expanded = toggleScheduleBtn.getAttribute("data-expanded") === "true";
      extras.forEach((row) => row.classList.toggle("hidden", expanded));
      toggleScheduleBtn.setAttribute("data-expanded", expanded ? "false" : "true");
      toggleScheduleBtn.textContent = expanded ? "Show all rows" : "Show first 12 rows";
    });
  }

  document.addEventListener("click", (event) => {
    const dismissAlert = event.target.closest("[data-dismiss-alert]");
    if (dismissAlert) {
      const alertBox = dismissAlert.closest("[data-alert-box]");
      if (alertBox) alertBox.remove();
      return;
    }

    const togglePwd = event.target.closest("[data-toggle-password]");
    if (togglePwd) {
      const wrapper = togglePwd.parentElement;
      const input = wrapper ? wrapper.querySelector("input") : null;
      if (!input) return;
      const show = input.type === "password";
      input.type = show ? "text" : "password";
      togglePwd.setAttribute("aria-label", show ? "Hide password" : "Show password");
      togglePwd.setAttribute("aria-pressed", show ? "true" : "false");
      togglePwd.innerHTML = `<i data-lucide="${show ? "eye-off" : "eye"}" class="w-4 h-4"></i>`;
      if (window.lucide) {
        window.lucide.createIcons();
      }
      return;
    }

    const trigger = event.target.closest("[data-confirm-delete]");
    if (!trigger || !dialog || !deleteForm) return;
    event.preventDefault();
    deleteForm.action = trigger.getAttribute("data-delete-url") || "";
    const msg = trigger.getAttribute("data-delete-message");
    if (deleteMessage && msg) {
      deleteMessage.textContent = msg;
    }
    dialog.showModal();
  });

  const kindsDataEl = document.getElementById("category-kinds-data");
  const kindSelect = document.querySelector('select[name="kind"]');
  const categorySelect = document.querySelector('select[name="category"]');
  if (kindsDataEl && kindSelect && categorySelect) {
    const categoryKinds = JSON.parse(kindsDataEl.textContent);
    const syncCategories = () => {
      const activeKind = kindSelect.value;
      Array.from(categorySelect.options).forEach((option) => {
        if (!option.value) return;
        const matches = !activeKind || categoryKinds[option.value] === activeKind;
        option.hidden = !matches;
        option.disabled = !matches;
      });
      const selected = categorySelect.options[categorySelect.selectedIndex];
      if (selected && selected.disabled) {
        categorySelect.value = "";
      }
    };
    syncCategories();
    kindSelect.addEventListener("change", syncCategories);
  }

  if (window.Chart) {
    window.Chart.defaults.font.family = "'Inter', system-ui, sans-serif";
    window.Chart.defaults.color = "#78716C";

    const expenseEl = document.getElementById("expense-doughnut");
    const expenseDataEl = document.getElementById("expense-chart-data");
    if (expenseEl && expenseDataEl) {
      const data = JSON.parse(expenseDataEl.textContent);
      if (data.labels && data.labels.length > 0) {
        new window.Chart(expenseEl, {
          type: "doughnut",
          data: {
            labels: data.labels,
            datasets: [
              {
                data: data.values,
                backgroundColor: [
                  "#14532D",
                  "#15803D",
                  "#D97706",
                  "#0D9488",
                  "#44403C",
                  "#CA8A04",
                  "#65A30D",
                  "#78716C",
                ],
                hoverOffset: 8,
                borderWidth: 3,
                borderColor: "#FFFFFF",
              },
            ],
          },
          options: {
            responsive: true,
            maintainAspectRatio: false,
            cutout: "68%",
            plugins: {
              legend: {
                position: "bottom",
                labels: { boxWidth: 10, padding: 14, usePointStyle: true },
              },
              tooltip: {
                backgroundColor: "#14532D",
                padding: 10,
                cornerRadius: 8,
                callbacks: {
                  label: (ctx) => ` ${ctx.label}: ${formatInrTooltip(ctx.parsed)}`,
                },
              },
            },
          },
        });
      }
    }

    const cashflowEl = document.getElementById("cashflow-bar");
    const cashflowDataEl = document.getElementById("cashflow-chart-data");
    if (cashflowEl && cashflowDataEl) {
      const data = JSON.parse(cashflowDataEl.textContent);
      new window.Chart(cashflowEl, {
        type: "bar",
        data: {
          labels: data.labels,
          datasets: [
            {
              label: "Income",
              data: data.income,
              backgroundColor: "#15803D",
              hoverBackgroundColor: "#166534",
              borderRadius: 6,
              borderSkipped: false,
            },
            {
              label: "Expense",
              data: data.expense,
              backgroundColor: "#D97706",
              hoverBackgroundColor: "#B45309",
              borderRadius: 6,
              borderSkipped: false,
            },
          ],
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          scales: {
            x: { grid: { display: false } },
            y: {
              beginAtZero: true,
              grid: { color: "rgba(28, 25, 23, 0.06)" },
              ticks: { callback: (val) => formatInrTooltip(val) },
            },
          },
          plugins: {
            legend: {
              position: "bottom",
              labels: { boxWidth: 10, padding: 14, usePointStyle: true },
            },
            tooltip: {
              backgroundColor: "#14532D",
              padding: 10,
              cornerRadius: 8,
              callbacks: {
                label: (ctx) => ` ${ctx.dataset.label}: ${formatInrTooltip(ctx.parsed.y)}`,
              },
            },
          },
        },
      });
    }
  }

  const projCategory = document.getElementById("proj-category");
  const projRate = document.getElementById("proj-rate");
  const expectedReturnsEl = document.getElementById("expected-returns-data");
  if (projCategory && projRate && expectedReturnsEl) {
    const returnsMap = JSON.parse(expectedReturnsEl.textContent);
    projCategory.addEventListener("change", () => {
      if (returnsMap[projCategory.value]) {
        projRate.value = returnsMap[projCategory.value];
      }
    });
  }

  renderInvestmentProjectionChart();
});

let projectionChartInstance = null;

function renderInvestmentProjectionChart() {
  if (!window.Chart) return;
  const canvas = document.getElementById("investment-projection-chart");
  const dataEl = document.getElementById("projection-chart-data");
  if (!canvas || !dataEl) return;
  if (projectionChartInstance) {
    projectionChartInstance.destroy();
  }
  const data = JSON.parse(dataEl.textContent);
  projectionChartInstance = new window.Chart(canvas, {
    type: "line",
    data: {
      labels: data.labels,
      datasets: [
        {
          label: "Conservative",
          data: data.conservative,
          borderColor: "#78716C",
          backgroundColor: "rgba(120, 113, 108, 0.08)",
          borderWidth: 2,
          pointRadius: 2.5,
          tension: 0.3,
        },
        {
          label: "Moderate",
          data: data.moderate,
          borderColor: "#D97706",
          backgroundColor: "rgba(217, 119, 6, 0.08)",
          borderWidth: 2.5,
          pointRadius: 3,
          tension: 0.3,
        },
        {
          label: "Optimistic",
          data: data.optimistic,
          borderColor: "#15803D",
          backgroundColor: "rgba(21, 128, 61, 0.14)",
          borderWidth: 2.5,
          fill: true,
          pointRadius: 3,
          tension: 0.3,
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: {
        legend: {
          position: "bottom",
          labels: { boxWidth: 10, padding: 12, usePointStyle: true },
        },
        tooltip: {
          backgroundColor: "#14532D",
          padding: 10,
          cornerRadius: 8,
          callbacks: {
            label: (ctx) => ` ${ctx.dataset.label}: ${formatInrTooltip(ctx.parsed.y)}`,
          },
        },
      },
      scales: {
        x: { grid: { display: false } },
        y: {
          beginAtZero: true,
          grid: { color: "rgba(28, 25, 23, 0.06)" },
          ticks: { callback: (val) => formatInrTooltip(val) },
        },
      },
    },
  });
}

document.addEventListener("htmx:afterSwap", () => {
  if (window.lucide) {
    window.lucide.createIcons();
  }
  renderInvestmentProjectionChart();
});

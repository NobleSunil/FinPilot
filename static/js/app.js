document.addEventListener("DOMContentLoaded", () => {
  if (window.lucide) {
    window.lucide.createIcons();
  }

  const sidebar = document.getElementById("sidebar");
  const backdrop = document.getElementById("sidebar-backdrop");
  const toggleBtn = document.getElementById("sidebar-toggle");
  const closeBtn = document.getElementById("sidebar-close");

  const openSidebar = () => {
    if (!sidebar) return;
    sidebar.classList.remove("-translate-x-full");
    if (backdrop) backdrop.classList.remove("hidden");
  };

  const closeSidebar = () => {
    if (!sidebar) return;
    sidebar.classList.add("-translate-x-full");
    if (backdrop) backdrop.classList.add("hidden");
  };

  if (toggleBtn) toggleBtn.addEventListener("click", openSidebar);
  if (closeBtn) closeBtn.addEventListener("click", closeSidebar);
  if (backdrop) backdrop.addEventListener("click", closeSidebar);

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
                  "#0B1F3A",
                  "#10B981",
                  "#3B82F6",
                  "#F59E0B",
                  "#8B5CF6",
                  "#EC4899",
                  "#14B8A6",
                  "#64748B",
                ],
                borderWidth: 2,
                borderColor: "#FFFFFF",
              },
            ],
          },
          options: {
            responsive: true,
            maintainAspectRatio: false,
            cutout: "66%",
            plugins: {
              legend: { position: "bottom", labels: { boxWidth: 12, padding: 14, usePointStyle: true } },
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
              backgroundColor: "#10B981",
              borderRadius: 6,
            },
            {
              label: "Expense",
              data: data.expense,
              backgroundColor: "#0B1F3A",
              borderRadius: 6,
            },
          ],
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          scales: {
            y: { beginAtZero: true },
          },
          plugins: {
            legend: { position: "bottom", labels: { boxWidth: 12, padding: 14 } },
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
          borderColor: "#64748B",
          backgroundColor: "rgba(100, 116, 139, 0.1)",
          tension: 0.25,
        },
        {
          label: "Moderate",
          data: data.moderate,
          borderColor: "#0B1F3A",
          backgroundColor: "rgba(11, 31, 58, 0.1)",
          tension: 0.25,
        },
        {
          label: "Optimistic",
          data: data.optimistic,
          borderColor: "#10B981",
          backgroundColor: "rgba(16, 185, 129, 0.15)",
          tension: 0.25,
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: {
        legend: { position: "bottom", labels: { boxWidth: 12, padding: 12, usePointStyle: true } },
      },
      scales: {
        y: { beginAtZero: true },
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

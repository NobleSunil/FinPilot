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

  const rootEl = document.documentElement;
  const sidebar = document.getElementById("app-sidebar");
  const sidebarToggle = document.getElementById("sidebar-toggle");
  const sidebarEdgeToggle = document.getElementById("sidebar-edge-toggle");
  const sidebarBackdrop = document.getElementById("sidebar-backdrop");
  const isDesktop = () => window.matchMedia("(min-width: 1024px)").matches;

  const syncSidebarAria = () => {
    const isOpen = isDesktop()
      ? !rootEl.classList.contains("fp-sidebar-collapsed")
      : rootEl.classList.contains("fp-mobile-sidebar-open");
    const label = isOpen ? "Close navigation menu" : "Open navigation menu";
    if (sidebarToggle) {
      sidebarToggle.setAttribute("aria-expanded", isOpen ? "true" : "false");
    }
    if (sidebarEdgeToggle) {
      sidebarEdgeToggle.setAttribute("aria-expanded", isOpen ? "true" : "false");
      sidebarEdgeToggle.setAttribute("aria-label", label);
      sidebarEdgeToggle.setAttribute("title", label);
    }
  };

  const setDesktopCollapsed = (collapsed) => {
    rootEl.classList.toggle("fp-sidebar-collapsed", collapsed);
    try {
      window.localStorage.setItem("fpSidebarCollapsed", collapsed ? "1" : "0");
    } catch {
      /* ignore storage errors */
    }
    syncSidebarAria();
  };

  const setMobileOpen = (open) => {
    rootEl.classList.toggle("fp-mobile-sidebar-open", open);
    syncSidebarAria();
  };

  const toggleSidebar = () => {
    if (isDesktop()) {
      setDesktopCollapsed(!rootEl.classList.contains("fp-sidebar-collapsed"));
    } else {
      setMobileOpen(!rootEl.classList.contains("fp-mobile-sidebar-open"));
    }
  };

  if (sidebar) {
    syncSidebarAria();
    if (sidebarToggle) sidebarToggle.addEventListener("click", toggleSidebar);
    if (sidebarEdgeToggle) sidebarEdgeToggle.addEventListener("click", toggleSidebar);
  }
  if (sidebarBackdrop) {
    sidebarBackdrop.addEventListener("click", () => setMobileOpen(false));
  }
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && !isDesktop() && rootEl.classList.contains("fp-mobile-sidebar-open")) {
      setMobileOpen(false);
    }
  });
  window.addEventListener("resize", () => {
    if (isDesktop()) setMobileOpen(false);
    syncSidebarAria();
  });

  const userMenuBtn = document.getElementById("user-menu-toggle");
  const userMenuPanel = document.getElementById("user-menu-panel");

  const backBtn = document.getElementById("fp-back-btn");
  if (backBtn) {
    backBtn.addEventListener("click", (event) => {
      const ref = document.referrer;
      let sameOriginRef = false;
      if (ref) {
        try {
          sameOriginRef =
            new URL(ref).origin === window.location.origin && ref !== window.location.href;
        } catch {
          sameOriginRef = false;
        }
      }
      if (sameOriginRef && window.history.length > 1) {
        event.preventDefault();
        window.history.back();
      }
    });
  }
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

    const dismissHtmx = event.target.closest("[data-dismiss-htmx-error]");
    if (dismissHtmx) {
      const errBox = document.getElementById("fp-htmx-error");
      if (errBox) errBox.classList.add("hidden");
      return;
    }

    const printBtn = event.target.closest("[data-print-report]");
    if (printBtn) {
      window.print();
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
    const titleEl = document.getElementById("confirm-delete-title");
    const submitEl = document.getElementById("confirm-delete-submit");
    if (titleEl) {
      titleEl.textContent = trigger.getAttribute("data-confirm-title") || "Confirm Deletion";
    }
    if (submitEl) {
      submitEl.textContent = trigger.getAttribute("data-confirm-label") || "Delete";
    }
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
      categorySelect.dispatchEvent(new Event("fp:sync"));
    };
    syncCategories();
    kindSelect.addEventListener("change", syncCategories);
  }

  enhanceSelects(document);
  enhanceDateInputs(document);

  document.querySelectorAll("[data-alert-box][data-auto-dismiss]").forEach((box) => {
    const ms = Number(box.getAttribute("data-auto-dismiss")) || 5000;
    window.setTimeout(() => {
      if (box && box.parentNode) box.remove();
    }, ms);
  });

  if (window.Chart) {
    window.Chart.defaults.font.family = "'Plus Jakarta Sans', system-ui, sans-serif";
    window.Chart.defaults.color = "#6E5D61";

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
                  "#800020",
                  "#C5A572",
                  "#5C0017",
                  "#A68552",
                  "#B43E5C",
                  "#D9BF93",
                  "#4A3538",
                  "#8C6D46",
                ],
                hoverOffset: 8,
                borderWidth: 3,
                borderColor: "#FFFDF9",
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
                backgroundColor: "#5C0017",
                borderColor: "#C5A572",
                borderWidth: 1,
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
              backgroundColor: "#800020",
              hoverBackgroundColor: "#5C0017",
              borderRadius: 6,
              borderSkipped: false,
            },
            {
              label: "Expense",
              data: data.expense,
              backgroundColor: "#C5A572",
              hoverBackgroundColor: "#A68552",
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
              grid: { color: "rgba(197, 165, 114, 0.22)" },
              ticks: { callback: (val) => formatInrTooltip(val) },
            },
          },
          plugins: {
            legend: {
              position: "bottom",
              labels: { boxWidth: 10, padding: 14, usePointStyle: true },
            },
            tooltip: {
              backgroundColor: "#5C0017",
              borderColor: "#C5A572",
              borderWidth: 1,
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

    const signupsEl = document.getElementById("staff-signups-bar");
    const signupsDataEl = document.getElementById("staff-signups-data");
    if (signupsEl && signupsDataEl) {
      const data = JSON.parse(signupsDataEl.textContent);
      new window.Chart(signupsEl, {
        type: "bar",
        data: {
          labels: data.labels,
          datasets: [
            {
              label: "New Users",
              data: data.values,
              backgroundColor: "#800020",
              hoverBackgroundColor: "#5C0017",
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
              ticks: { precision: 0 },
              grid: { color: "rgba(197, 165, 114, 0.22)" },
            },
          },
          plugins: {
            legend: { display: false },
            tooltip: {
              backgroundColor: "#5C0017",
              borderColor: "#C5A572",
              borderWidth: 1,
              padding: 10,
              cornerRadius: 8,
            },
          },
        },
      });
    }

    const allocEl = document.getElementById("allocation-doughnut");
    const allocDataEl = document.getElementById("allocation-chart-data");
    if (allocEl && allocDataEl) {
      const data = JSON.parse(allocDataEl.textContent);
      if (data.labels && data.labels.length > 0) {
        new window.Chart(allocEl, {
          type: "doughnut",
          data: {
            labels: data.labels,
            datasets: [
              {
                data: data.values,
                backgroundColor: [
                  "#800020",
                  "#C5A572",
                  "#5C0017",
                  "#A68552",
                  "#B43E5C",
                  "#D9BF93",
                  "#4A3538",
                  "#8C6D46",
                  "#6E5D61",
                ],
                hoverOffset: 8,
                borderWidth: 3,
                borderColor: "#FFFDF9",
              },
            ],
          },
          options: {
            responsive: true,
            maintainAspectRatio: false,
            cutout: "66%",
            plugins: {
              legend: {
                position: "bottom",
                labels: { boxWidth: 10, padding: 12, usePointStyle: true },
              },
              tooltip: {
                backgroundColor: "#5C0017",
                borderColor: "#C5A572",
                borderWidth: 1,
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
  renderNetWorthForecastChart();

  const tabButtons = document.querySelectorAll("[data-forecast-tab]");
  const tabPanels = document.querySelectorAll("[data-forecast-panel]");
  if (tabButtons.length && tabPanels.length) {
    const activateTab = (targetName) => {
      tabButtons.forEach((btn) => {
        const active = btn.getAttribute("data-forecast-tab") === targetName;
        btn.classList.toggle("fp-pill-link-active", active);
        btn.classList.toggle("bg-[#800020]", active);
        btn.classList.toggle("text-[#FAF7F0]", active);
        btn.classList.toggle("text-[#6E5D61]", !active);
      });
      tabPanels.forEach((panel) => {
        panel.classList.toggle("hidden", panel.getAttribute("data-forecast-panel") !== targetName);
      });
    };
    tabButtons.forEach((btn) => {
      btn.addEventListener("click", () => activateTab(btn.getAttribute("data-forecast-tab")));
    });
  }
});

let projectionChartInstance = null;
let nwForecastChartInstance = null;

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
          borderColor: "#6E5D61",
          backgroundColor: "rgba(110, 93, 97, 0.08)",
          borderWidth: 2,
          pointRadius: 2.5,
          tension: 0.3,
        },
        {
          label: "Moderate",
          data: data.moderate,
          borderColor: "#C5A572",
          backgroundColor: "rgba(197, 165, 114, 0.14)",
          borderWidth: 2.5,
          pointRadius: 3,
          tension: 0.3,
        },
        {
          label: "Optimistic",
          data: data.optimistic,
          borderColor: "#800020",
          backgroundColor: "rgba(128, 0, 32, 0.12)",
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
          backgroundColor: "#5C0017",
          borderColor: "#C5A572",
          borderWidth: 1,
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
          grid: { color: "rgba(197, 165, 114, 0.22)" },
          ticks: { callback: (val) => formatInrTooltip(val) },
        },
      },
    },
  });
}

document.addEventListener("htmx:beforeRequest", () => {
  const errBox = document.getElementById("fp-htmx-error");
  if (errBox) errBox.classList.add("hidden");
});

const showHtmxError = () => {
  const errBox = document.getElementById("fp-htmx-error");
  if (errBox) errBox.classList.remove("hidden");
};
document.addEventListener("htmx:responseError", showHtmxError);
document.addEventListener("htmx:sendError", showHtmxError);

document.addEventListener("htmx:afterSwap", (event) => {
  if (window.lucide) {
    window.lucide.createIcons();
  }
  enhanceSelects(event.target || document);
  enhanceDateInputs(event.target || document);
  renderInvestmentProjectionChart();
  renderNetWorthForecastChart();
});

function renderNetWorthForecastChart() {
  if (!window.Chart) return;
  const canvas = document.getElementById("nw-forecast-chart");
  const dataEl = document.getElementById("nw-chart-data");
  if (!canvas || !dataEl) return;
  if (nwForecastChartInstance) {
    nwForecastChartInstance.destroy();
  }
  const data = JSON.parse(dataEl.textContent);
  nwForecastChartInstance = new window.Chart(canvas, {
    type: "line",
    data: {
      labels: data.labels,
      datasets: [
        {
          label: "Conservative",
          data: data.conservative,
          borderColor: "#6E5D61",
          backgroundColor: "rgba(110, 93, 97, 0.08)",
          borderWidth: 2,
          pointRadius: 2,
          tension: 0.28,
        },
        {
          label: "Moderate",
          data: data.moderate,
          borderColor: "#C5A572",
          backgroundColor: "rgba(197, 165, 114, 0.14)",
          borderWidth: 2.5,
          pointRadius: 2.5,
          tension: 0.28,
        },
        {
          label: "Optimistic",
          data: data.optimistic,
          borderColor: "#800020",
          backgroundColor: "rgba(128, 0, 32, 0.12)",
          borderWidth: 2.5,
          fill: true,
          pointRadius: 2.5,
          tension: 0.28,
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
          backgroundColor: "#5C0017",
          borderColor: "#C5A572",
          borderWidth: 1,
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
          grid: { color: "rgba(197, 165, 114, 0.22)" },
          ticks: { callback: (val) => formatInrTooltip(val) },
        },
      },
    },
  });
}

let selectGlobalListenersBound = false;

function closeAllCustomSelects(exceptWrap = null) {
  document.querySelectorAll(".fp-select-wrap.is-open, .fp-date-wrap.is-open").forEach((wrap) => {
    if (wrap === exceptWrap) return;
    wrap.classList.remove("is-open");
    const btn = wrap.querySelector(".fp-select-trigger, .fp-date-trigger");
    const menu = wrap.querySelector(".fp-select-menu, .fp-date-menu");
    if (btn) btn.setAttribute("aria-expanded", "false");
    if (menu) menu.classList.add("hidden");
  });
}

function bindPopupGlobalClose() {
  if (selectGlobalListenersBound) return;
  selectGlobalListenersBound = true;
  document.addEventListener("click", (event) => {
    if (!event.target.closest(".fp-select-wrap, .fp-date-wrap")) {
      closeAllCustomSelects();
    }
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") {
      closeAllCustomSelects();
    }
  });
}

function enhanceSelects(root) {
  const scope = root && root.querySelectorAll ? root : document;
  bindPopupGlobalClose();

  scope.querySelectorAll("select:not([multiple])").forEach((select) => {
    if (select.dataset.fpEnhanced === "1") return;
    select.dataset.fpEnhanced = "1";

    const wrap = document.createElement("div");
    wrap.className = "fp-select-wrap";
    select.parentNode.insertBefore(wrap, select);
    wrap.appendChild(select);
    select.classList.add("fp-native-select-hidden");
    select.tabIndex = -1;

    const trigger = document.createElement("button");
    trigger.type = "button";
    trigger.className = "fp-select-trigger";
    trigger.setAttribute("aria-haspopup", "listbox");
    trigger.setAttribute("aria-expanded", "false");

    const labelSpan = document.createElement("span");
    labelSpan.className = "truncate";
    trigger.appendChild(labelSpan);
    trigger.insertAdjacentHTML(
      "beforeend",
      '<svg class="fp-select-chevron" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m6 9 6 6 6-6"/></svg>'
    );

    const menu = document.createElement("div");
    menu.className = "fp-select-menu hidden";
    menu.setAttribute("role", "listbox");

    wrap.appendChild(trigger);
    wrap.appendChild(menu);

    const syncTrigger = () => {
      const selectedOpt = select.options[select.selectedIndex] || select.options[0];
      labelSpan.textContent = selectedOpt ? selectedOpt.textContent : "Select";
    };

    const buildMenu = () => {
      menu.innerHTML = "";
      Array.from(select.options).forEach((opt) => {
        if (opt.hidden || opt.disabled) return;
        const item = document.createElement("button");
        item.type = "button";
        item.className = "fp-select-option";
        item.setAttribute("role", "option");
        item.dataset.value = opt.value;
        const isSelected = opt.value === select.value;
        if (isSelected) {
          item.classList.add("is-selected");
          item.setAttribute("aria-selected", "true");
        }
        const textSpan = document.createElement("span");
        textSpan.className = "truncate";
        textSpan.textContent = opt.textContent;
        item.appendChild(textSpan);
        if (isSelected) {
          item.insertAdjacentHTML(
            "beforeend",
            '<svg class="w-3.5 h-3.5 text-[#E2C99C] shrink-0" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M20 6 9 17l-5-5"/></svg>'
          );
        }
        item.addEventListener("click", () => {
          const changed = select.value !== opt.value;
          select.value = opt.value;
          syncTrigger();
          closeAllCustomSelects();
          trigger.focus();
          if (changed) {
            select.dispatchEvent(new Event("change", { bubbles: true }));
          }
        });
        menu.appendChild(item);
      });
    };

    trigger.addEventListener("click", (event) => {
      event.stopPropagation();
      const willOpen = !wrap.classList.contains("is-open");
      closeAllCustomSelects(willOpen ? wrap : null);
      if (willOpen) {
        buildMenu();
        wrap.classList.add("is-open");
        menu.classList.remove("hidden");
        trigger.setAttribute("aria-expanded", "true");
        const active = menu.querySelector(".fp-select-option.is-selected");
        if (active) active.scrollIntoView({ block: "nearest" });
      } else {
        closeAllCustomSelects();
      }
    });

    trigger.addEventListener("keydown", (event) => {
      const isOpen = wrap.classList.contains("is-open");
      if (event.key === "ArrowDown" || event.key === "ArrowUp") {
        event.preventDefault();
        if (!isOpen) {
          trigger.click();
        }
        const items = Array.from(menu.querySelectorAll(".fp-select-option"));
        if (!items.length) return;
        const currIdx = items.findIndex((el) => el.classList.contains("is-highlighted"));
        const selIdx = items.findIndex((el) => el.classList.contains("is-selected"));
        const baseIdx = currIdx >= 0 ? currIdx : Math.max(selIdx, 0);
        const nextIdx =
          event.key === "ArrowDown"
            ? (baseIdx + 1) % items.length
            : (baseIdx - 1 + items.length) % items.length;
        items.forEach((el) => el.classList.remove("is-highlighted"));
        items[nextIdx].classList.add("is-highlighted");
        items[nextIdx].scrollIntoView({ block: "nearest" });
      } else if (event.key === "Enter" && isOpen) {
        const highlighted = menu.querySelector(".fp-select-option.is-highlighted");
        if (highlighted) {
          event.preventDefault();
          highlighted.click();
        }
      }
    });

    select.addEventListener("change", syncTrigger);
    select.addEventListener("fp:sync", syncTrigger);
    syncTrigger();
  });
}

const FP_MONTHS_SHORT = [
  "Jan", "Feb", "Mar", "Apr", "May", "Jun",
  "Jul", "Aug", "Sep", "Oct", "Nov", "Dec",
];
const FP_MONTHS_FULL = [
  "January", "February", "March", "April", "May", "June",
  "July", "August", "September", "October", "November", "December",
];
const FP_WEEKDAYS = ["Su", "Mo", "Tu", "We", "Th", "Fr", "Sa"];

function enhanceDateInputs(root) {
  const scope = root && root.querySelectorAll ? root : document;
  bindPopupGlobalClose();

  scope.querySelectorAll('input[type="date"], input[type="month"]').forEach((input) => {
    if (input.dataset.fpEnhanced === "1") return;
    input.dataset.fpEnhanced = "1";

    const isMonthMode = input.type === "month";
    const wrap = document.createElement("div");
    wrap.className = "fp-date-wrap";
    input.parentNode.insertBefore(wrap, input);
    wrap.appendChild(input);
    input.classList.add("fp-native-select-hidden");
    input.tabIndex = -1;

    const trigger = document.createElement("button");
    trigger.type = "button";
    trigger.className = "fp-date-trigger";
    trigger.setAttribute("aria-haspopup", "dialog");
    trigger.setAttribute("aria-expanded", "false");

    const labelSpan = document.createElement("span");
    labelSpan.className = "truncate";
    trigger.appendChild(labelSpan);
    trigger.insertAdjacentHTML(
      "beforeend",
      '<svg class="w-4 h-4 text-[#C5A572] shrink-0" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect width="18" height="18" x="3" y="4" rx="2"/><path d="M16 2v4"/><path d="M8 2v4"/><path d="M3 10h18"/></svg>'
    );

    const menu = document.createElement("div");
    menu.className = "fp-date-menu hidden";
    menu.setAttribute("role", "dialog");

    wrap.appendChild(trigger);
    wrap.appendChild(menu);

    const pad2 = (n) => String(n).padStart(2, "0");

    const parseVal = () => {
      const raw = (input.value || "").trim();
      if (!raw) return null;
      const parts = raw.split("-").map(Number);
      if (isMonthMode && parts.length >= 2 && parts[0] && parts[1]) {
        return { y: parts[0], m: parts[1] - 1, d: 1 };
      }
      if (!isMonthMode && parts.length === 3 && parts[0] && parts[1] && parts[2]) {
        return { y: parts[0], m: parts[1] - 1, d: parts[2] };
      }
      return null;
    };

    const syncLabel = () => {
      const parsed = parseVal();
      if (!parsed) {
        const placeholder = input.getAttribute("aria-label") || (isMonthMode ? "Select month" : "dd-mm-yyyy");
        labelSpan.textContent = placeholder;
        labelSpan.classList.add("text-[#6E5D61]");
      } else if (isMonthMode) {
        labelSpan.textContent = `${FP_MONTHS_FULL[parsed.m]} ${parsed.y}`;
        labelSpan.classList.remove("text-[#6E5D61]");
      } else {
        labelSpan.textContent = `${pad2(parsed.d)} ${FP_MONTHS_SHORT[parsed.m]} ${parsed.y}`;
        labelSpan.classList.remove("text-[#6E5D61]");
      }
    };

    const now = new Date();
    const init = parseVal() || { y: now.getFullYear(), m: now.getMonth(), d: now.getDate() };
    let viewYear = init.y;
    let viewMonth = init.m;

    const commitValue = (newVal) => {
      const changed = input.value !== newVal;
      input.value = newVal;
      syncLabel();
      closeAllCustomSelects();
      trigger.focus();
      if (changed) {
        input.dispatchEvent(new Event("input", { bubbles: true }));
        input.dispatchEvent(new Event("change", { bubbles: true }));
      }
    };

    const renderCalendar = () => {
      const selected = parseVal();
      menu.innerHTML = "";

      const header = document.createElement("div");
      header.className = "flex items-center justify-between mb-3";

      const prevBtn = document.createElement("button");
      prevBtn.type = "button";
      prevBtn.className = "fp-date-nav-btn";
      prevBtn.setAttribute("aria-label", isMonthMode ? "Previous year" : "Previous month");
      prevBtn.innerHTML = '<svg class="w-3.5 h-3.5" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="m15 18-6-6 6-6"/></svg>';
      prevBtn.addEventListener("click", (e) => {
        e.stopPropagation();
        if (isMonthMode) {
          viewYear -= 1;
        } else {
          viewMonth -= 1;
          if (viewMonth < 0) {
            viewMonth = 11;
            viewYear -= 1;
          }
        }
        renderCalendar();
      });

      const title = document.createElement("span");
      title.className = "fp-display text-sm font-bold text-[#800020]";
      title.textContent = isMonthMode ? String(viewYear) : `${FP_MONTHS_FULL[viewMonth]} ${viewYear}`;

      const nextBtn = document.createElement("button");
      nextBtn.type = "button";
      nextBtn.className = "fp-date-nav-btn";
      nextBtn.setAttribute("aria-label", isMonthMode ? "Next year" : "Next month");
      nextBtn.innerHTML = '<svg class="w-3.5 h-3.5" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="m9 18 6-6-6-6"/></svg>';
      nextBtn.addEventListener("click", (e) => {
        e.stopPropagation();
        if (isMonthMode) {
          viewYear += 1;
        } else {
          viewMonth += 1;
          if (viewMonth > 11) {
            viewMonth = 0;
            viewYear += 1;
          }
        }
        renderCalendar();
      });

      header.append(prevBtn, title, nextBtn);
      menu.appendChild(header);

      if (isMonthMode) {
        const grid = document.createElement("div");
        grid.className = "grid grid-cols-3 gap-1.5";
        FP_MONTHS_SHORT.forEach((mLabel, mIdx) => {
          const btn = document.createElement("button");
          btn.type = "button";
          btn.className = "fp-date-cell";
          btn.textContent = mLabel;
          if (viewYear === now.getFullYear() && mIdx === now.getMonth()) {
            btn.classList.add("is-today");
          }
          if (selected && selected.y === viewYear && selected.m === mIdx) {
            btn.classList.add("is-selected");
          }
          btn.addEventListener("click", (e) => {
            e.stopPropagation();
            commitValue(`${viewYear}-${pad2(mIdx + 1)}`);
          });
          grid.appendChild(btn);
        });
        menu.appendChild(grid);
      } else {
        const weekRow = document.createElement("div");
        weekRow.className = "grid grid-cols-7 gap-1 mb-1 text-center";
        FP_WEEKDAYS.forEach((day) => {
          const span = document.createElement("span");
          span.className = "text-[11px] font-semibold text-[#6E5D61]";
          span.textContent = day;
          weekRow.appendChild(span);
        });
        menu.appendChild(weekRow);

        const firstDay = new Date(viewYear, viewMonth, 1).getDay();
        const daysInMonth = new Date(viewYear, viewMonth + 1, 0).getDate();
        const grid = document.createElement("div");
        grid.className = "grid grid-cols-7 gap-1";

        for (let i = 0; i < firstDay; i += 1) {
          grid.appendChild(document.createElement("span"));
        }
        for (let d = 1; d <= daysInMonth; d += 1) {
          const btn = document.createElement("button");
          btn.type = "button";
          btn.className = "fp-date-cell";
          btn.textContent = String(d);
          if (viewYear === now.getFullYear() && viewMonth === now.getMonth() && d === now.getDate()) {
            btn.classList.add("is-today");
          }
          if (selected && selected.y === viewYear && selected.m === viewMonth && selected.d === d) {
            btn.classList.add("is-selected");
          }
          btn.addEventListener("click", (e) => {
            e.stopPropagation();
            commitValue(`${viewYear}-${pad2(viewMonth + 1)}-${pad2(d)}`);
          });
          grid.appendChild(btn);
        }
        menu.appendChild(grid);
      }

      const footer = document.createElement("div");
      footer.className = "flex items-center justify-between gap-2 mt-3 pt-2.5 border-t border-[#C5A572]/30 text-xs";

      const clearBtn = document.createElement("button");
      clearBtn.type = "button";
      clearBtn.className = "px-2 py-1 rounded-lg text-[#6E5D61] hover:text-[#800020] hover:bg-[#FAF7F0] font-medium transition-colors";
      clearBtn.textContent = "Clear";
      clearBtn.addEventListener("click", (e) => {
        e.stopPropagation();
        commitValue("");
      });

      const todayBtn = document.createElement("button");
      todayBtn.type = "button";
      todayBtn.className = "px-2.5 py-1 rounded-lg bg-[#FAF7F0] text-[#800020] border border-[#C5A572]/60 hover:bg-[#800020] hover:text-[#FAF7F0] font-semibold transition-colors";
      todayBtn.textContent = isMonthMode ? "This Month" : "Today";
      todayBtn.addEventListener("click", (e) => {
        e.stopPropagation();
        const iso = isMonthMode
          ? `${now.getFullYear()}-${pad2(now.getMonth() + 1)}`
          : `${now.getFullYear()}-${pad2(now.getMonth() + 1)}-${pad2(now.getDate())}`;
        commitValue(iso);
      });

      footer.append(clearBtn, todayBtn);
      menu.appendChild(footer);
    };

    trigger.addEventListener("click", (event) => {
      event.stopPropagation();
      const willOpen = !wrap.classList.contains("is-open");
      closeAllCustomSelects(willOpen ? wrap : null);
      if (willOpen) {
        const current = parseVal();
        if (current) {
          viewYear = current.y;
          viewMonth = current.m;
        } else {
          viewYear = now.getFullYear();
          viewMonth = now.getMonth();
        }
        renderCalendar();
        wrap.classList.add("is-open");
        menu.classList.remove("hidden");
        const rect = wrap.getBoundingClientRect();
        menu.classList.toggle("is-align-right", rect.left + 290 > window.innerWidth);
        trigger.setAttribute("aria-expanded", "true");
      } else {
        closeAllCustomSelects();
      }
    });

    input.addEventListener("change", syncLabel);
    syncLabel();
  });
}

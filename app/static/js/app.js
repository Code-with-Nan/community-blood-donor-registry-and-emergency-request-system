/* Rakt Setu — progressive enhancement.
   Everything here is optional: forms post and pages render without it. */
(function () {
  "use strict";

  document.documentElement.classList.add("js");

  var $ = function (selector, scope) {
    return (scope || document).querySelector(selector);
  };
  var $$ = function (selector, scope) {
    return Array.prototype.slice.call((scope || document).querySelectorAll(selector));
  };

  /* ---- Sticky header shadow --------------------------------------------- */
  var header = $("[data-header]");
  if (header) {
    var onScroll = function () {
      header.classList.toggle("is-scrolled", window.scrollY > 8);
    };
    window.addEventListener("scroll", onScroll, { passive: true });
    onScroll();
  }

  /* ---- Mobile navigation ------------------------------------------------- */
  var navToggle = $("[data-nav-toggle]");
  if (header && navToggle) {
    var setNav = function (open) {
      header.classList.toggle("is-open", open);
      navToggle.setAttribute("aria-expanded", open ? "true" : "false");
      var label = $(".sr-only", navToggle);
      if (label) label.textContent = open ? "Close menu" : "Open menu";
    };

    navToggle.addEventListener("click", function () {
      setNav(!header.classList.contains("is-open"));
    });

    $$("[data-nav] a").forEach(function (link) {
      link.addEventListener("click", function () {
        setNav(false);
      });
    });

    document.addEventListener("keydown", function (event) {
      if (event.key === "Escape" && header.classList.contains("is-open")) {
        setNav(false);
        navToggle.focus();
      }
    });

    document.addEventListener("click", function (event) {
      if (
        header.classList.contains("is-open") &&
        !header.contains(event.target)
      ) {
        setNav(false);
      }
    });
  }

  /* ---- Flash messages ---------------------------------------------------- */
  $$("[data-flash-close]").forEach(function (button) {
    button.addEventListener("click", function () {
      var flash = button.closest(".flash");
      if (!flash) return;
      flash.style.opacity = "0";
      flash.style.transform = "translateY(-4px)";
      window.setTimeout(function () {
        flash.remove();
      }, 180);
    });
  });

  /* ---- Confirm dialog ---------------------------------------------------- */
  var dialog = $("[data-confirm-dialog]");
  if (dialog && typeof dialog.showModal === "function") {
    var pendingForm = null;

    document.addEventListener("submit", function (event) {
      var form = event.target;
      if (!(form instanceof HTMLFormElement)) return;
      if (!form.hasAttribute("data-confirm")) return;
      if (form.getAttribute("data-confirmed") === "1") {
        form.removeAttribute("data-confirmed");
        return;
      }
      event.preventDefault();
      pendingForm = form;
      var title = $("[data-confirm-title]", dialog);
      var copy = $("[data-confirm-copy]", dialog);
      if (title) title.textContent = "One moment";
      if (copy) copy.textContent = form.getAttribute("data-confirm");
      dialog.showModal();
    });

    dialog.addEventListener("close", function () {
      if (dialog.returnValue === "confirm" && pendingForm) {
        var form = pendingForm;
        pendingForm = null;
        form.setAttribute("data-confirmed", "1");
        if (typeof form.requestSubmit === "function") {
          form.requestSubmit();
        } else {
          form.submit();
        }
      } else {
        pendingForm = null;
      }
      dialog.returnValue = "";
    });
  }

  /* ---- Password visibility ---------------------------------------------- */
  $$("[data-toggle-password]").forEach(function (button) {
    var input = document.getElementById(button.getAttribute("aria-controls"));
    if (!input) return;
    button.addEventListener("click", function () {
      var reveal = input.type === "password";
      input.type = reveal ? "text" : "password";
      button.textContent = reveal ? "Hide" : "Show";
      button.setAttribute("aria-pressed", reveal ? "true" : "false");
    });
  });

  /* ---- Character counters ------------------------------------------------ */
  $$("[data-counter]").forEach(function (field) {
    var output = $("[data-counter-output]", field.closest(".field") || document);
    if (!output) return;
    var update = function () {
      output.textContent = String(field.value.length);
    };
    field.addEventListener("input", update);
    update();
  });

  /* ---- Availability auto-submit ----------------------------------------- */
  $$("[data-autosubmit]").forEach(function (form) {
    var toggle = $("[data-switch]", form);
    if (!toggle) return;
    toggle.addEventListener("change", function () {
      if (typeof form.requestSubmit === "function") {
        form.requestSubmit();
      } else {
        form.submit();
      }
    });
  });

  /* ---- Role switch on registration -------------------------------------- */
  var roleForm = $("[data-role-form]");
  if (roleForm) {
    var donorFields = $("[data-donor-fields]", roleForm);
    var roleOptions = $$("[data-role-option]", roleForm);
    var syncRole = function () {
      var selected = roleOptions.filter(function (option) {
        return option.checked;
      })[0];
      var isDonor = !selected || selected.value === "donor";
      if (donorFields) {
        donorFields.hidden = !isDonor;
      }
      $$("[data-required-when-donor]", roleForm).forEach(function (field) {
        if (isDonor) {
          field.setAttribute("data-donor-active", "1");
        } else {
          field.removeAttribute("data-donor-active");
          field.removeAttribute("aria-invalid");
          var wrap = field.closest(".field");
          if (wrap) {
            var stale = $(".field-error[data-client-error]", wrap);
            if (stale) stale.remove();
          }
        }
      });
    };
    roleOptions.forEach(function (option) {
      option.addEventListener("change", syncRole);
    });
    syncRole();
  }

  /* ---- Hospital list filtered by city ----------------------------------- */
  var citySelect = $("[data-city-select]");
  var hospitalInput = $("[data-hospital-input]");
  var hospitalData = $("#hospital-data");
  if (citySelect && hospitalInput && hospitalData) {
    var hospitalsByCity = {};
    try {
      hospitalsByCity = JSON.parse(hospitalData.textContent) || {};
    } catch (error) {
      hospitalsByCity = {};
    }
    var list = $("datalist#hospital-options");
    var fillHospitals = function () {
      if (!list) return;
      var names = hospitalsByCity[citySelect.value] || [];
      list.innerHTML = "";
      names.forEach(function (name) {
        var option = document.createElement("option");
        option.value = name;
        list.appendChild(option);
      });
      if (
        hospitalInput.value &&
        names.indexOf(hospitalInput.value) === -1 &&
        names.length
      ) {
        hospitalInput.setCustomValidity("");
      }
    };
    citySelect.addEventListener("change", fillHospitals);
    fillHospitals();
  }

  /* ---- Minimum date on future fields ------------------------------------ */
  $$("[data-future]").forEach(function (field) {
    var now = new Date();
    now.setMinutes(now.getMinutes() - now.getTimezoneOffset());
    field.min = now.toISOString().slice(0, 16);
  });

  /* ---- Client-side validation ------------------------------------------- */
  var emailPattern = /^[^@\s]+@[^@\s]+\.[A-Za-z]{2,}$/;

  var labelFor = function (field) {
    var wrap = field.closest(".field") || field.closest("fieldset");
    var label = wrap ? wrap.querySelector("label") : null;
    var text = label ? label.textContent.replace(/\s+/g, " ").trim() : "";
    text = text.replace(/\s*\(optional\)\s*$/i, "").replace(/\s*\(.+?\)\s*$/, "");
    return text || "This field";
  };

  var showError = function (field, message) {
    var wrap = field.closest(".field") || field.closest("fieldset") || field.parentNode;
    if (!wrap) return;
    var name = field.name || field.id;
    var target = $('[data-error-for="' + name + '"]', wrap);
    if (!target) {
      target = document.createElement("p");
      target.className = "field-error";
      target.setAttribute("data-client-error", "1");
      target.setAttribute("data-error-for", name);
      wrap.appendChild(target);
    }
    target.textContent = message;
    target.hidden = false;
    field.setAttribute("aria-invalid", "true");
    field.closest(".field") && field.closest(".field").classList.add("has-error");
  };

  var clearError = function (field) {
    var wrap = field.closest(".field") || field.closest("fieldset");
    if (!wrap) return;
    var name = field.name || field.id;
    var target = $('[data-error-for="' + name + '"]', wrap);
    if (target && target.hasAttribute("data-client-error")) {
      target.remove();
    } else if (target) {
      target.hidden = true;
    }
    field.removeAttribute("aria-invalid");
    var fieldWrap = field.closest(".field");
    if (fieldWrap) fieldWrap.classList.remove("has-error");
  };

  var valuesFor = function (form, name) {
    return $$('input[name="' + name + '"]:checked', form).map(function (input) {
      return input.value;
    });
  };

  var validateField = function (form, field) {
    var required = field.hasAttribute("data-required");
    if (field.hasAttribute("data-required-when-donor")) {
      var donorSelected = valuesFor(form, "role")[0] !== "requester";
      required = donorSelected;
    }
    var name = field.name || field.id;
    var isRadio = field.type === "radio" || field.type === "checkbox";
    var value = isRadio ? valuesFor(form, name)[0] || "" : field.value.trim();

    if (field.type === "checkbox") {
      value = field.checked ? "1" : "";
    }

    if (required && !value) {
      if (field.type === "radio") {
        showError(field, "Choose one option.");
      } else if (field.type === "checkbox") {
        showError(field, "Please tick this box to continue.");
      } else {
        showError(field, labelFor(field) + " is needed.");
      }
      return false;
    }

    if (!value) return true;

    var min = parseInt(field.getAttribute("data-min") || "0", 10);
    if (min && value.length < min && field.type !== "radio") {
      if (field.type === "email") {
        showError(field, "Enter a complete email address.");
      } else if (name === "password") {
        showError(field, "Use at least " + min + " characters.");
      } else {
        showError(field, labelFor(field) + " is too short.");
      }
      return false;
    }

    if (field.type === "email" && !emailPattern.test(value)) {
      showError(field, "Enter a complete email address, like name@example.com.");
      return false;
    }

    if (name === "phone" || name === "contact_phone") {
      var digits = value.replace(/\D/g, "");
      if (digits.length < 10 || digits.length > 13) {
        showError(field, "Use a 10-digit mobile number, with or without +91.");
        return false;
      }
    }

    if (name === "password" && !/\d/.test(value)) {
      showError(field, "Include at least one number.");
      return false;
    }

    var matchName = field.getAttribute("data-match");
    if (matchName) {
      var other = $('input[name="' + matchName + '"]', form);
      if (other && other.value !== field.value) {
        showError(field, "The two passwords don’t match.");
        return false;
      }
    }

    var ageField = field.getAttribute("name");
    if (ageField === "date_of_birth" && field.value) {
      var dob = new Date(field.value + "T00:00:00");
      var age = new Date().getFullYear() - dob.getFullYear();
      var month = new Date().getMonth() - dob.getMonth();
      if (month < 0 || (month === 0 && new Date().getDate() < dob.getDate())) {
        age -= 1;
      }
      if (age < 18 || age > 65) {
        showError(field, "Donors must be between 18 and 65 years old.");
        return false;
      }
    }

    if (ageField === "weight_kg" && field.value) {
      var weight = parseFloat(field.value);
      if (isNaN(weight) || weight < 50 || weight > 250) {
        showError(field, "Whole-blood donation requires at least 50 kg.");
        return false;
      }
    }

    clearError(field);
    return true;
  };

  $$("form[data-validate]").forEach(function (form) {
    var fields = $$("input, select, textarea", form).filter(function (field) {
      return (
        field.type !== "hidden" &&
        field.type !== "submit" &&
        field.type !== "button" &&
        field.name
      );
    });

    fields.forEach(function (field) {
      var eventName = field.type === "checkbox" || field.type === "radio" ? "change" : "input";
      field.addEventListener(eventName, function () {
        if (field.getAttribute("aria-invalid") === "true") {
          validateField(form, field);
        }
      });
    });

    form.addEventListener("submit", function (event) {
      var firstInvalid = null;
      var seenRadio = {};

      fields.forEach(function (field) {
        if (field.type === "radio") {
          if (seenRadio[field.name]) return;
          seenRadio[field.name] = true;
        }
        if (!validateField(form, field) && !firstInvalid) {
          firstInvalid = field;
        }
      });

      if (firstInvalid) {
        event.preventDefault();
        firstInvalid.focus({ preventScroll: true });
        var top =
          firstInvalid.getBoundingClientRect().top + window.scrollY - 120;
        window.scrollTo({ top: top, behavior: "smooth" });
      }
    });
  });

  /* ---- 15-second request tracking --------------------------------------- */
  var detail = $("[data-request-detail]");
  if (detail) {
    var statusUrl = detail.getAttribute("data-status-url");
    var version = detail.getAttribute("data-version") || "";
    var ownStatus = null;
    var busy = false;
    var failures = 0;

    var formatTime = function (iso) {
      if (!iso) return "—";
      var date = new Date(iso);
      if (isNaN(date.getTime())) return "—";
      return date.toLocaleString("en-IN", {
        day: "numeric",
        month: "short",
        hour: "numeric",
        minute: "2-digit",
      });
    };

    var setLive = function (text, quiet) {
      var tag = $("[data-live-tag]");
      if (!tag) return;
      tag.classList.toggle("live-tag--quiet", !!quiet);
      var label = tag.lastChild;
      if (label && label.nodeType === 3) {
        label.textContent = " " + text;
      }
    };

    var applyStatus = function (payload) {
      var badge = $("[data-status-badge]");
      if (badge && payload.status) {
        badge.className = "status status--" + payload.status;
        badge.textContent = payload.status_label || payload.status;
      }

      var count = $("[data-response-count]");
      if (count) {
        if (payload.accepted_count) {
          count.textContent = payload.accepted_count + " accepted";
        } else if (payload.notified_count) {
          count.textContent = payload.notified_count + " notified";
        } else {
          count.textContent = "No responses yet";
        }
      }

      var timeline = $("[data-timeline]");
      if (timeline && Array.isArray(payload.timeline)) {
        payload.timeline.forEach(function (step) {
          var item = timeline.querySelector('[data-step="' + step.key + '"]');
          if (!item) return;
          item.className = "timeline-step is-" + step.state;
          var time = $("[data-time]", item);
          if (time) {
            time.textContent = step.at ? formatTime(step.at) : "—";
            if (step.at) {
              time.setAttribute("datetime", step.at);
            } else {
              time.removeAttribute("datetime");
            }
          }
          var copy = $(".timeline-step__body p", item);
          if (copy && step.detail) copy.textContent = step.detail;
        });
      }

      var region = $("[data-accepted-region]");
      if (region && Array.isArray(payload.accepted)) {
        var list = $("[data-accepted-list]", region);
        var empty = $("[data-accepted-empty]", region);
        if (list) {
          list.innerHTML = "";
          payload.accepted.forEach(function (person) {
            var li = document.createElement("li");
            li.className = "responder";

            var avatar = document.createElement("span");
            avatar.className = "avatar";
            avatar.textContent = (person.name || "?").charAt(0).toUpperCase();

            var body = document.createElement("div");
            body.className = "responder__body";
            var name = document.createElement("p");
            name.className = "responder__name";
            name.textContent = person.name || "Donor";
            var group = document.createElement("span");
            group.textContent = person.blood_group || "";
            name.appendChild(group);
            var meta = document.createElement("p");
            meta.className = "responder__meta";
            meta.textContent =
              (person.area || "Nearby") +
              " · accepted " +
              (person.responded_at ? formatTime(person.responded_at) : "recently");
            body.appendChild(name);
            body.appendChild(meta);

            var contact = document.createElement("div");
            contact.className = "responder__contact";
            var call = document.createElement("a");
            call.className = "btn btn--ghost btn--small";
            call.href = "tel:" + (person.phone || "");
            call.textContent = person.phone || "Call";
            var state = document.createElement("span");
            state.className = "responder__status";
            state.textContent = person.status === "donated" ? "Donated" : "Accepted";
            contact.appendChild(call);
            contact.appendChild(state);

            li.appendChild(avatar);
            li.appendChild(body);
            li.appendChild(contact);
            list.appendChild(li);
          });
          list.hidden = payload.accepted.length === 0;
        }
        if (empty) {
          empty.hidden = payload.accepted.length > 0;
        }
      }

      var updated = $("[data-updated-label]");
      if (updated) updated.textContent = "Checked just now";
      var inline = $("[data-updated-inline]");
      if (inline) inline.textContent = "just now";

      if (payload.own_match) {
        var nextStatus = payload.own_match.status;
        if (ownStatus && nextStatus !== ownStatus) {
          window.location.reload();
          return;
        }
        ownStatus = nextStatus;
      }

      if (payload.status !== "pending" && payload.status !== "verified" && payload.status !== "matching") {
        // A closed request does not need a timer any more.
        window.setTimeout(function () {
          setLive("Final", true);
        }, 10);
      }
    };

    var poll = function () {
      if (busy || document.visibilityState === "hidden" || !navigator.onLine) {
        return;
      }
      busy = true;
      fetch(statusUrl, {
        headers: { Accept: "application/json" },
        credentials: "same-origin",
        cache: "no-store",
      })
        .then(function (response) {
          if (!response.ok) throw new Error("Status " + response.status);
          return response.json();
        })
        .then(function (payload) {
          failures = 0;
          setLive("Live", false);
          if (payload.version && payload.version !== version) {
            version = payload.version;
            applyStatus(payload);
          }
        })
        .catch(function () {
          failures += 1;
          if (failures >= 2) setLive("Reconnecting", true);
        })
        .finally(function () {
          busy = false;
        });
    };

    window.setInterval(poll, 15000);
    document.addEventListener("visibilitychange", function () {
      if (document.visibilityState === "visible") poll();
    });
  }

  /* ---- Print buttons ----------------------------------------------------- */
  $$("[data-print]").forEach(function (button) {
    button.addEventListener("click", function () {
      window.print();
    });
  });

  /* ---- Reveal sections that opt in -------------------------------------- */
  var reveals = $$("[data-reveal]");
  if (reveals.length) {
    if ("IntersectionObserver" in window) {
      var observer = new IntersectionObserver(
        function (entries) {
          entries.forEach(function (entry) {
            if (entry.isIntersecting) {
              entry.target.classList.add("is-visible");
              observer.unobserve(entry.target);
            }
          });
        },
        { rootMargin: "0px 0px -8% 0px", threshold: 0.08 }
      );
      reveals.forEach(function (element) {
        element.classList.add("reveal");
        observer.observe(element);
      });
    } else {
      reveals.forEach(function (element) {
        element.classList.add("is-visible");
      });
    }
  }
})();

/* Hugo Barbershop - Vanilla JavaScript */
(() => {
  "use strict";

  const mobileHeader = document.querySelector(".hugo-mobile-header");
  const menuToggle = document.querySelector(".hugo-menu-toggle");
  const mobileMenu = document.querySelector("#hugo-mobile-menu");

  const closeMenu = () => {
    if (!mobileHeader || !menuToggle) return;
    mobileHeader.classList.remove("is-open");
    menuToggle.setAttribute("aria-expanded", "false");
    menuToggle.setAttribute("aria-label", "باز کردن منو");
  };

  const openMenu = () => {
    if (!mobileHeader || !menuToggle) return;
    mobileHeader.classList.add("is-open");
    menuToggle.setAttribute("aria-expanded", "true");
    menuToggle.setAttribute("aria-label", "بستن منو");
  };

  if (mobileHeader && menuToggle && mobileMenu) {
    menuToggle.addEventListener("click", () => {
      const isOpen = menuToggle.getAttribute("aria-expanded") === "true";
      isOpen ? closeMenu() : openMenu();
    });

    mobileMenu.querySelectorAll('a[href^="#"]').forEach((link) => {
      link.addEventListener("click", closeMenu);
    });

    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape") closeMenu();
    });

    document.addEventListener("click", (event) => {
      if (
        mobileHeader.classList.contains("is-open") &&
        !mobileHeader.contains(event.target)
      ) {
        closeMenu();
      }
    });

    window.addEventListener("resize", () => {
      if (window.innerWidth >= 1200) closeMenu();
    });
  }

  // Smooth in-page navigation for both desktop and mobile links.
  document.querySelectorAll('a[href^="#"]').forEach((link) => {
    link.addEventListener("click", (event) => {
      const targetId = link.getAttribute("href");
      if (!targetId || targetId === "#") return;

      const target = document.querySelector(targetId);
      if (!target) return;

      event.preventDefault();
      target.scrollIntoView({ behavior: "smooth", block: "start" });

      if (history.replaceState) {
        history.replaceState(null, "", targetId);
      }
    });
  });

  // Recreate the subtle scroll reveal used by the original Framer design.
  const revealItems = document.querySelectorAll(".hugo-reveal");
  const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  if (reduceMotion || !("IntersectionObserver" in window)) {
    revealItems.forEach((item) => item.classList.add("is-visible"));
  } else {
    const revealObserver = new IntersectionObserver(
      (entries, observer) => {
        entries.forEach((entry) => {
          if (entry.isIntersecting) {
            entry.target.classList.add("is-visible");
            observer.unobserve(entry.target);
          }
        });
      },
      {
        threshold: 0.12,
        rootMargin: "0px 0px -48px 0px"
      }
    );

    revealItems.forEach((item) => revealObserver.observe(item));
  }

  // The downloaded template has no working backend endpoint.
  // Never pretend that a contact form was sent successfully.
  const contactForm = document.querySelector("#hugo-contact-form");
  const formNotice = document.querySelector(".hugo-form-notice");

  if (contactForm && formNotice) {
    contactForm.addEventListener("submit", (event) => {
      event.preventDefault();

      if (!contactForm.reportValidity()) return;

      const honeypot = contactForm.querySelector(
        'input[name="website"], input[name="company"]'
      );
      if (honeypot && honeypot.value.trim() !== "") return;

      formNotice.hidden = false;
      formNotice.textContent =
        "اطلاعات فرم وارد شد، اما ارسال واقعی هنوز فعال نیست. برای دریافت پیام‌ها باید ایمیل یا بک‌اند اختصاصی به سایت متصل شود.";
      formNotice.scrollIntoView({ behavior: "smooth", block: "nearest" });
    });
  }
})();

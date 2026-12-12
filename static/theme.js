/* =========================================================================
   2909.IN SHARED RUNTIME: LIVE IST CLOCK & SYNCED DARK/LIGHT THEME
   Exposes window.SiteTheme = { getTheme, setTheme } and dispatches 'themechange'
   ========================================================================= */
(function () {
  'use strict';

  var STORAGE_KEY = 'theme';
  var lightMediaQuery = window.matchMedia
    ? window.matchMedia('(prefers-color-scheme: light)')
    : null;

  /* -----------------------------------------------------------------------
     1. LIVE IST CLOCK (Asia/Kolkata, 24-hour format)
     ----------------------------------------------------------------------- */
  function updateTime() {
    var el = document.getElementById('localtime');
    if (!el) return;
    try {
      var now = new Date();
      el.textContent = now.toLocaleTimeString('en-IN', {
        timeZone: 'Asia/Kolkata',
        hour: '2-digit',
        minute: '2-digit',
        second: '2-digit',
        hour12: false
      });
    } catch (err) {
      // Gracefully ignore if Intl timeZone is unavailable
    }
  }

  /* -----------------------------------------------------------------------
     2. SYNCED DARK / LIGHT THEME (localStorage key: 'theme')
     ----------------------------------------------------------------------- */
  function getSavedTheme() {
    try {
      var saved = localStorage.getItem(STORAGE_KEY);
      return saved === 'light' || saved === 'dark' ? saved : null;
    } catch (err) {
      return null;
    }
  }

  function getEffectiveTheme() {
    var attr = document.documentElement.getAttribute('data-theme');
    if (attr === 'light' || attr === 'dark') return attr;
    if (lightMediaQuery && lightMediaQuery.matches) return 'light';
    return 'dark';
  }

  function updateAvatar(activeTheme) {
    var avatarImg = document.getElementById('avatarImg');
    if (!avatarImg) return;
    var targetSrc = activeTheme === 'light'
      ? (avatarImg.getAttribute('data-light-src') || 'photo-light.jpg')
      : (avatarImg.getAttribute('data-dark-src') || 'photo-dark.jpg');

    if (avatarImg.getAttribute('src') !== targetSrc) {
      avatarImg.style.display = 'block';
      if (avatarImg.nextElementSibling) {
        avatarImg.nextElementSibling.style.display = 'none';
      }
      avatarImg.setAttribute('src', targetSrc);
    }
  }

  function updateToggleButton(activeTheme) {
    var btn = document.getElementById('themeToggle');
    if (!btn) return;
    var nextLabel = activeTheme === 'light'
      ? 'Switch to dark theme'
      : 'Switch to light theme';
    btn.setAttribute('aria-pressed', activeTheme === 'light' ? 'true' : 'false');
    btn.setAttribute('aria-label', nextLabel);
    btn.setAttribute('title', nextLabel);
  }

  function notifyThemeChange(activeTheme) {
    try {
      window.dispatchEvent(new CustomEvent('themechange', {
        detail: { theme: activeTheme }
      }));
    } catch (err) {
      // Ignore CustomEvent issues in restricted environments
    }
  }

  function applyTheme(theme, persist) {
    if (theme !== 'light' && theme !== 'dark') return;
    document.documentElement.setAttribute('data-theme', theme);
    if (persist) {
      try {
        localStorage.setItem(STORAGE_KEY, theme);
      } catch (err) {
        // Ignore storage errors in restricted contexts
      }
    }
    updateAvatar(theme);
    updateToggleButton(theme);
    notifyThemeChange(theme);
  }

  function init() {
    updateTime();
    setInterval(updateTime, 1000);

    var saved = getSavedTheme();
    if (saved) {
      applyTheme(saved, false);
    } else {
      var effective = getEffectiveTheme();
      updateAvatar(effective);
      updateToggleButton(effective);
    }

    var themeToggle = document.getElementById('themeToggle');
    if (themeToggle) {
      themeToggle.addEventListener('click', function () {
        var nextTheme = getEffectiveTheme() === 'light' ? 'dark' : 'light';
        applyTheme(nextTheme, true);
      });
    }

    if (lightMediaQuery) {
      var onMediaChange = function () {
        if (!getSavedTheme()) {
          var effective = getEffectiveTheme();
          updateAvatar(effective);
          updateToggleButton(effective);
          notifyThemeChange(effective);
        }
      };
      if (lightMediaQuery.addEventListener) {
        lightMediaQuery.addEventListener('change', onMediaChange);
      } else if (lightMediaQuery.addListener) {
        lightMediaQuery.addListener(onMediaChange);
      }
    }

    window.addEventListener('storage', function (e) {
      if (e.key === STORAGE_KEY && (e.newValue === 'light' || e.newValue === 'dark')) {
        applyTheme(e.newValue, false);
      }
    });
  }

  window.SiteTheme = {
    getTheme: getEffectiveTheme,
    setTheme: function (theme) {
      applyTheme(theme, true);
    }
  };

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();

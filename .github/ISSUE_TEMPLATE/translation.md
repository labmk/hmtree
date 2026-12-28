---
name: Translation
about: Add or correct a language
labels: i18n
---

**Language and code** (e.g. Deutsch / `de`)

**New language or a correction?**

**Checklist**
- [ ] Started from `GET /api/i18n/template.json` (or `backend/i18n/en.json`)
- [ ] `_meta.label` is the language's own name
- [ ] No keys invented that are not in the template
- [ ] Placeholders and punctuation preserved

Untranslated keys fall back to English, so a partial translation is welcome.

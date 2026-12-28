/* hmtree — a family tree you host yourself.
 * Copyright (C) 2026 the hmtree contributors
 *
 * Licensed under the MIT License. See LICENSE.
 */
import { getAppName, t } from '../i18n'
import { Help } from './Help'

/* ABOUT: what this is, which build, installed or in a browser, and how to use it
 * (hmkit design/webapp.md §7c). It is the second entry behind the account button
 * and it replaced the "?" button that sat in the bar (
 * blocks/ui.md "Behind the account button"): Help is not a top-level control, and
 * About is where a person looks for the number a report opens with.
 *
 * The version row, read `no-store` from the unauthenticated /api/version route, and the
 * installed-or-browser fact are in Help's body (`VersionRow`), so there is one place that
 * states them and this sheet cannot drift from it. */
export function About({ onClose }: { onClose: () => void }) {
  return (
    <Help title={t('about')} onClose={onClose}
          head={<h2 className="aboutname">{getAppName()}</h2>} />
  )
}

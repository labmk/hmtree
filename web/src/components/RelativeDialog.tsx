/* hmtree — a family tree you host yourself.
 * Copyright (C) 2026 the hmtree contributors
 *
 * Licensed under the MIT License. See LICENSE.
 */
/* Adding a relative — one dialog, reached from two places.
 *
 * The details sheet and the canvas ring were opening different forms for the
 * same job: the sheet's had a search box for an existing person, the ring's
 * only ever created a new one. So whether you could attach a person who is
 * already in the tree depended on which button you had pressed, which is not a
 * distinction anybody could have guessed.
 *
 * Every kind now offers both, in the same order, because both are ordinary. A
 * child is usually new. A SPOUSE usually is not — marrying two people already
 * in the tree is how two branches join, and it was the case the ring could not
 * do at all.
 */
import { Modal, AddChildForm, AddSpouseForm, AddParentForm } from './Dialog'
import { t } from '../i18n'

export type RelKind = 'parent' | 'spouse' | 'child'

export function RelativeDialog({ kind, personId, unionId, treeId, onClose, onDone }: {
  kind: RelKind
  personId: number
  /** Which marriage a child joins. null means "this person, no second parent",
   *  which the server reads the same way it reads a bare add. */
  unionId?: number | null
  treeId: number
  onClose: () => void
  onDone: () => void
}) {
  const title = kind === 'parent' ? t('addParent')
              : kind === 'spouse' ? t('spouseTitle') : t('childTitle')
  return (
    <Modal title={title} onClose={onClose}>
      {kind === 'parent' && (
        <AddParentForm personId={personId} treeId={treeId}
                       onClose={onClose} onDone={onDone} />
      )}
      {kind === 'spouse' && (
        <AddSpouseForm personId={personId} treeId={treeId}
                       onClose={onClose} onDone={onDone} />
      )}
      {kind === 'child' && (
        <AddChildForm parentId={personId} unionId={unionId ?? null} treeId={treeId}
                      onClose={onClose} onDone={onDone} />
      )}
    </Modal>
  )
}

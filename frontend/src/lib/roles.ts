import type { RoleId } from '@/state/ops'

/**
 * UI gating only (T2-Z2). The server re-checks every command and its 409/403 wins;
 * these rules just stop the UI offering buttons a role cannot use, with the reason.
 */
const APPROVERS: RoleId[] = ['sre', 'platform']
const ATTRIBUTION_REVIEWERS: RoleId[] = ['owner']
const OPERATORS: RoleId[] = ['sre', 'platform', 'owner']

const label: Record<RoleId, string> = { sre: 'SRE on-call', platform: 'Platform engineer', owner: 'Service owner', manager: 'Eng manager' }
const names = (rs: RoleId[]) => rs.map((r) => label[r]).join(' or ')

export interface Gate {
  allowed: boolean
  reason?: string
}
const gate = (role: RoleId, allowed: RoleId[]): Gate =>
  allowed.includes(role) ? { allowed: true } : { allowed: false, reason: `Requires ${names(allowed)} role (you are ${label[role]})` }

export const canApprove = (role: RoleId) => gate(role, APPROVERS)
export const canReviewAttribution = (role: RoleId) => gate(role, ATTRIBUTION_REVIEWERS)
/** Execute, verify, close: any human operator; Eng manager is read-only. */
export const canOperate = (role: RoleId) => gate(role, OPERATORS)
/** Close: SRE on-call or Platform engineer (the backend answers 403 FORBIDDEN_ROLE for anyone else). */
export const canClose = (role: RoleId) => gate(role, APPROVERS)
export const isReadOnly = (role: RoleId) => role === 'manager'

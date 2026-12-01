import type { ChecklistRule } from "./index";
import { connectionRules } from "./connections";
import { hostDefaultRules } from "./host-defaults";
import { toolRules } from "./tools";

/**
 * Every Setup Checklist item, in display order. A slice that adds a Connection or setting adds its
 * rules in its own file and spreads them here.
 */
export const SETUP_CHECKLIST_RULES: readonly ChecklistRule[] = [...hostDefaultRules, ...connectionRules, ...toolRules];

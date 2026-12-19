import Std.Tactic
set_option autoImplicit false
open Classical
-- Genesis project SHA-256 dbde4bf213951ebc9b2b39c0e4e878516a16980592ced8eb2c659fac1135d86b

noncomputable def g_debit (p0 : Int) (p1 : Int) : Int :=
  (if (p1 > p0) then p0 else (p0 - p1))
theorem feasible_debit : ∃ (p0 : Int) (p1 : Int), (((-9007199254740991 : Int) ≤ p0 ∧ p0 ≤ 9007199254740991) ∧ ((-9007199254740991 : Int) ≤ p1 ∧ p1 ≤ 9007199254740991) ∧ ((p0 ≥ (0 : Int)) ∧ (p1 ≥ (0 : Int)))) := by
  first
  | exact ⟨(0), (0), by decide⟩
  | exact ⟨(1), (1), by decide⟩
  | exact ⟨(-1), (-1), by decide⟩
  | exact ⟨(2), (2), by decide⟩
  | exact ⟨(-2), (-2), by decide⟩
  | exact ⟨(9007199254740991), (9007199254740991), by decide⟩
  | exact ⟨(-9007199254740991), (-9007199254740991), by decide⟩
  | exact ⟨(9007199254740990), (9007199254740990), by decide⟩
  | exact ⟨(-9007199254740990), (-9007199254740990), by decide⟩
  | exact ⟨(1), (0), by decide⟩
  | exact ⟨(-1), (0), by decide⟩
  | exact ⟨(0), (1), by decide⟩
  | exact ⟨(-1), (1), by decide⟩
  | exact ⟨(0), (-1), by decide⟩
  | exact ⟨(1), (-1), by decide⟩
#print axioms feasible_debit
theorem valid_debit (p0 : Int) (p1 : Int) :
    ((((-9007199254740991 : Int) ≤ p0 ∧ p0 ≤ 9007199254740991) ∧ ((-9007199254740991 : Int) ≤ p1 ∧ p1 ≤ 9007199254740991)) → ((((True ∧ ((p0 ≥ (0 : Int)) ∧ (p1 ≥ (0 : Int)))) ∧ (¬ (p1 > p0))) → ((-9007199254740991 : Int) ≤ (p0 - p1) ∧ (p0 - p1) ≤ 9007199254740991)) ∧ ((True ∧ ((p0 ≥ (0 : Int)) ∧ (p1 ≥ (0 : Int)))) → (((g_debit p0 p1) ≥ (0 : Int)) ∧ ((g_debit p0 p1) ≤ p0))) ∧ (((True ∧ ((p0 ≥ (0 : Int)) ∧ (p1 ≥ (0 : Int)))) ∧ (p1 ≤ p0)) → ((-9007199254740991 : Int) ≤ (p0 - p1) ∧ (p0 - p1) ≤ 9007199254740991)) ∧ ((True ∧ ((p0 ≥ (0 : Int)) ∧ (p1 ≥ (0 : Int)))) → ((p1 ≤ p0) → ((g_debit p0 p1) = (p0 - p1)))) ∧ ((True ∧ ((p0 ≥ (0 : Int)) ∧ (p1 ≥ (0 : Int)))) → ((p1 > p0) → ((g_debit p0 p1) = p0))))) := by
  try unfold g_debit
  repeat' first | omega | split | grind
#print axioms valid_debit

noncomputable def g_distance (p0 : Int) : Int :=
  (if (p0 < (0 : Int)) then (-p0) else p0)
theorem valid_distance (p0 : Int) :
    ((((-9007199254740991 : Int) ≤ p0 ∧ p0 ≤ 9007199254740991)) → (((g_distance p0) ≥ (0 : Int)) ∧ ((p0 < (0 : Int)) → ((g_distance p0) = (-p0))) ∧ ((p0 ≥ (0 : Int)) → ((g_distance p0) = p0)))) := by
  try unfold g_distance
  repeat' first | omega | split | grind
#print axioms valid_distance

noncomputable def g_available (p0 : Int) (p1 : Int) : Prop :=
  ((if (p0 < (0 : Int)) then (-p0) else p0) ≤ p1)
theorem feasible_available : ∃ (p0 : Int) (p1 : Int), (((-9007199254740991 : Int) ≤ p0 ∧ p0 ≤ 9007199254740991) ∧ ((-9007199254740991 : Int) ≤ p1 ∧ p1 ≤ 9007199254740991) ∧ (p1 ≥ (1 : Int))) := by
  first
  | exact ⟨(0), (0), by decide⟩
  | exact ⟨(1), (1), by decide⟩
  | exact ⟨(-1), (-1), by decide⟩
  | exact ⟨(2), (2), by decide⟩
  | exact ⟨(-2), (-2), by decide⟩
  | exact ⟨(9007199254740991), (9007199254740991), by decide⟩
  | exact ⟨(-9007199254740991), (-9007199254740991), by decide⟩
  | exact ⟨(9007199254740990), (9007199254740990), by decide⟩
  | exact ⟨(-9007199254740990), (-9007199254740990), by decide⟩
  | exact ⟨(1), (0), by decide⟩
  | exact ⟨(-1), (0), by decide⟩
  | exact ⟨(0), (1), by decide⟩
  | exact ⟨(-1), (1), by decide⟩
  | exact ⟨(0), (-1), by decide⟩
  | exact ⟨(1), (-1), by decide⟩
#print axioms feasible_available
theorem valid_available (p0 : Int) (p1 : Int) :
    ((((-9007199254740991 : Int) ≤ p0 ∧ p0 ≤ 9007199254740991) ∧ ((-9007199254740991 : Int) ≤ p1 ∧ p1 ≤ 9007199254740991)) → (((True ∧ (p1 ≥ (1 : Int))) → ((if (p0 < (0 : Int)) then (-p0) else p0) ≥ (0 : Int))) ∧ ((True ∧ (p1 ≥ (1 : Int))) → ((p0 < (0 : Int)) → ((if (p0 < (0 : Int)) then (-p0) else p0) = (-p0)))) ∧ ((True ∧ (p1 ≥ (1 : Int))) → ((p0 ≥ (0 : Int)) → ((if (p0 < (0 : Int)) then (-p0) else p0) = p0))) ∧ ((True ∧ (p1 ≥ (1 : Int))) → (((g_available p0 p1) ↔ ((p0 ≥ (-p1)) ∧ (p0 ≤ p1))))))) := by
  try unfold g_available
  repeat' first | omega | split | grind
#print axioms valid_available

import Std.Tactic

-- Nonnegative branch of native/runtime.rs fold_rem. The negative branch
-- retains signed remainder. Bounds below also exclude i64 overflow.
def foldRem (x k : Nat) : Nat :=
  let m := 2^k - 1
  let v := (x &&& m) + (x >>> k)
  if v ≥ m then v - m else v

theorem fold_correct (x k : Nat) (hx : x ≤ 9007199254740991)
    (lo : 27 ≤ k) (hi : k ≤ 52) :
    foldRem x k = x % (2^k - 1) ∧
    (x &&& (2^k - 1)) + (x >>> k) < 2^53 := by
  unfold foldRem
  simp only [Nat.and_two_pow_sub_one_eq_mod, Nat.shiftRight_eq_div_pow]
  have lower : 2^27 ≤ 2^k := Nat.pow_le_pow_right (by decide) lo
  have upper : 2^k ≤ 2^52 := Nat.pow_le_pow_right (by decide) hi
  generalize h : 2^k = b at *
  have small : x / b < 2^26 := by
    apply (Nat.div_lt_iff_lt_mul (by omega : b > 0)).mpr
    omega
  have r := Nat.mod_lt x (by omega : b > 0)
  have equiv : x % b + x / b + (b-1)*(x/b) = x := by
    have hmul := Nat.add_mul (b-1) 1 (x/b)
    rw [Nat.sub_add_cancel (by omega : 1 ≤ b), Nat.one_mul] at hmul
    have hdiv := Nat.mod_add_div x b
    omega
  have eqmod : x % (b-1) = (x%b + x/b) % (b-1) := by
    conv => lhs; arg 1; rw [← equiv]
    rw [Nat.add_mul_mod_self_left]
  rw [eqmod]
  dsimp
  split
  · rw [Nat.mod_eq_sub_mod (by omega : b-1 ≤ x%b + x/b), Nat.mod_eq_of_lt (by omega : x%b + x/b - (b-1) < b-1)]
    omega
  · rw [Nat.mod_eq_of_lt (by omega : x%b + x/b < b-1)]
    omega

#print axioms fold_correct

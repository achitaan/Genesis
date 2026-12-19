// Small subset of the public LLVM 19 C API. Opaque refs have pointer ABI.
extern "C" {
using Ref = void *;
void LLVMInitializeX86TargetInfo();
void LLVMInitializeX86Target();
void LLVMInitializeX86TargetMC();
void LLVMInitializeX86AsmPrinter();
Ref LLVMGetGlobalContext();
Ref LLVMCreateMemoryBufferWithMemoryRangeCopy(const char *, size_t,
                                              const char *);
int LLVMParseIRInContext(Ref, Ref, Ref *, char **);
int LLVMVerifyModule(Ref, int, char **);
int LLVMGetTargetFromTriple(const char *, Ref *, char **);
Ref LLVMCreateTargetMachine(Ref, const char *, const char *, const char *, int,
                            int, int);
Ref LLVMCreatePassBuilderOptions();
Ref LLVMRunPasses(Ref, const char *, Ref, Ref);
char *LLVMGetErrorMessage(Ref);
int LLVMTargetMachineEmitToFile(Ref, Ref, const char *, int, char **);
void LLVMDisposeModule(Ref);
void LLVMDisposeTargetMachine(Ref);
void LLVMDisposePassBuilderOptions(Ref);
}
void object(const string &ir, const string &dest) {
  LLVMInitializeX86TargetInfo();
  LLVMInitializeX86Target();
  LLVMInitializeX86TargetMC();
  LLVMInitializeX86AsmPrinter();
  Ref module = nullptr, target = nullptr;
  char *error = nullptr;
  auto src = LLVMCreateMemoryBufferWithMemoryRangeCopy(ir.data(), ir.size(),
                                                       "Genesis");
  if (LLVMParseIRInContext(LLVMGetGlobalContext(), src, &module, &error) ||
      LLVMVerifyModule(module, 2, &error))
    fail(error);
  auto triple = "x86_64-pc-linux-gnu";
  if (LLVMGetTargetFromTriple(triple, &target, &error))
    fail(error);
  auto tm = LLVMCreateTargetMachine(target, triple, "x86-64", "", 3, 2, 0);
  need(tm, "no LLVM target");
  auto opts = LLVMCreatePassBuilderOptions();
  if (auto e = LLVMRunPasses(module, "default<O3>", tm, opts))
    fail(LLVMGetErrorMessage(e));
  if (LLVMVerifyModule(module, 2, &error) ||
      LLVMTargetMachineEmitToFile(tm, module, dest.c_str(), 1, &error))
    fail(error);
  LLVMDisposePassBuilderOptions(opts);
  LLVMDisposeTargetMachine(tm);
  LLVMDisposeModule(module);
}

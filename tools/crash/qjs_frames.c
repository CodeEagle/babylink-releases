/* Compile a script with the same QuickJS that Pocket's guest runtime uses and list the
 * functions whose call frame is largest. JS_CallInternal keeps a non-async function's
 * arguments, locals and operand stack on the C stack: (args + vars + stack) * 16 bytes.
 * Build: cc -O0 -I<quickjs dir> qjs_frames.c <quickjs dir>/{libregexp,libunicode,cutils,...}.c -lm
 */
#include "quickjs.c"

typedef struct { JSFunctionBytecode *b; long frame; int depth; } Row;
static Row rows[200000];
static int nrows;

static void walk(JSContext *ctx, JSFunctionBytecode *b, int depth) {
  if (nrows >= (int)(sizeof rows / sizeof rows[0])) return;
  long args = b->arg_count > b->defined_arg_count ? b->arg_count : b->defined_arg_count;
  rows[nrows].b = b;
  rows[nrows].frame = (args + b->var_count + b->stack_size) * (long)sizeof(JSValue);
  rows[nrows].depth = depth;
  nrows++;
  for (int i = 0; i < b->cpool_count; i++) {
    JSValue v = b->cpool[i];
    if (JS_VALUE_GET_TAG(v) == JS_TAG_FUNCTION_BYTECODE)
      walk(ctx, (JSFunctionBytecode *)JS_VALUE_GET_PTR(v), depth + 1);
  }
}

static int cmp(const void *a, const void *b) {
  long x = ((const Row *)a)->frame, y = ((const Row *)b)->frame;
  return x < y ? 1 : x > y ? -1 : 0;
}

int main(int argc, char **argv) {
  if (argc < 2) { fprintf(stderr, "usage: qjs_frames app.js [top]\n"); return 2; }
  int top = argc > 2 ? atoi(argv[2]) : 25;
  FILE *f = fopen(argv[1], "rb");
  if (!f) { perror(argv[1]); return 1; }
  fseek(f, 0, SEEK_END); long n = ftell(f); fseek(f, 0, SEEK_SET);
  char *src = malloc(n + 1); fread(src, 1, n, f); src[n] = 0; fclose(f);
  JSRuntime *rt = JS_NewRuntime();
  JS_SetMaxStackSize(rt, 0);
  JSContext *ctx = JS_NewContext(rt);
  JSValue fn = JS_Eval(ctx, src, n, argv[1], JS_EVAL_TYPE_GLOBAL | JS_EVAL_FLAG_COMPILE_ONLY);
  if (JS_IsException(fn)) {
    JSValue e = JS_GetException(ctx);
    const char *s = JS_ToCString(ctx, e);
    fprintf(stderr, "compile failed: %s\n", s ? s : "?");
    return 1;
  }
  walk(ctx, (JSFunctionBytecode *)JS_VALUE_GET_PTR(fn), 0);
  qsort(rows, nrows, sizeof rows[0], cmp);
  printf("%d functions; largest call frames (bytes = (args+vars+stack)*%d):\n", nrows, (int)sizeof(JSValue));
  for (int i = 0; i < nrows && i < top; i++) {
    JSFunctionBytecode *b = rows[i].b;
    char name[128];
    JS_AtomGetStr(ctx, name, sizeof name, b->func_name);
    printf("%8ld B  vars=%-6d stack=%-6d args=%-3d depth=%-3d %s  first vars:", rows[i].frame,
           b->var_count, b->stack_size, b->arg_count, rows[i].depth, name[0] ? name : "(anonymous)");
    for (int k = 0; b->vardefs && k < b->var_count && k < 6; k++) {
      char vn[64];
      JS_AtomGetStr(ctx, vn, sizeof vn, b->vardefs[b->arg_count + k].var_name);
      printf(" %s", vn);
    }
    printf("\n");
  }
  return 0;
}

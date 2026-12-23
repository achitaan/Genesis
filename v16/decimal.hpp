#pragma once
#include <tmmintrin.h>
#include <array>
// Three signed fields of 1..3 bytes plus trailing separators fit in 12
// bytes. A separator mask selects a fixed byte shuffle. A zero table entry
// leaves input untouched so the scalar decoder can handle arbitrary text.
namespace decimal_batch {
struct alignas(16) Layout {
  unsigned char shuffle[16]{};
  unsigned char signs[16]{};
  unsigned consumed=0, allowed=0;
};
struct Plans {
  std::array<unsigned char,4096> ids{};
  Layout layout[28]{};
  constexpr Plans() {
    int id=0;
    for (int a=1;a<=3;++a)
      for (int b=1;b<=3;++b)
        for (int c=1;c<=3;++c) {
          auto &plan=layout[++id];
          for (int j=0;j<16;++j)
            plan.shuffle[j]=plan.signs[j]=128;
          unsigned mask=0, pos=0, slot=0;
          for (int width : {a,b,c}) {
            if (width>1) plan.allowed |= 1u<<pos;
            plan.signs[slot+3]=pos;
            for (int i=0;i<width;++i)
              plan.shuffle[slot+3-width+i]=pos++;
            mask |= 1u<<pos++;
            slot+=4;
          }
          plan.consumed=pos;
          for (unsigned k=mask;k<4096;k+=1u<<pos) ids[k]=id;
        }
  }
};
inline constexpr Plans plans{};
__attribute__((target("ssse3")))
static void decode(const char *&p,const char *end,I *out,I &n) {
  auto weights=_mm_setr_epi8(100,10,1,0,100,10,1,0,100,10,1,0,0,0,0,0);
  while (end-p>=16 && n+3<=chunkSize) {
    auto bytes=_mm_loadu_si128(reinterpret_cast<const __m128i *>(p));
    auto spaces=_mm_cmpeq_epi8(bytes,_mm_set1_epi8(' '));
    unsigned id=plans.ids[_mm_movemask_epi8(spaces)&4095];
    if (!id) break;
    auto &plan=plans.layout[id];
    auto minus=_mm_cmpeq_epi8(bytes,_mm_set1_epi8('-'));
    auto digits=_mm_sub_epi8(bytes,_mm_set1_epi8('0'));
    auto valid=_mm_cmpeq_epi8(_mm_min_epu8(digits,_mm_set1_epi8(9)),digits);
    int bad=~_mm_movemask_epi8(_mm_or_si128(spaces,valid));
    // A non-digit may only be '-' in the first byte of a multi-byte token.
    if (bad & ((1u<<plan.consumed)-1) &
        ~(plan.allowed & _mm_movemask_epi8(minus))) break;
    auto gather=_mm_load_si128(reinterpret_cast<const __m128i *>(plan.shuffle));
    auto fields=_mm_shuffle_epi8(_mm_and_si128(digits,valid),gather);
    auto pairs=_mm_maddubs_epi16(fields,weights);
    auto values=_mm_madd_epi16(pairs,_mm_set1_epi16(1));
    auto signs=_mm_shuffle_epi8(minus,_mm_load_si128(
                       reinterpret_cast<const __m128i *>(plan.signs)));
    auto result=_mm_sign_epi32(values,_mm_or_si128(signs,_mm_set1_epi32(1)));
    out[n]=_mm_cvtsi128_si32(result);
    out[n+1]=_mm_cvtsi128_si32(_mm_srli_si128(result,4));
    out[n+2]=_mm_cvtsi128_si32(_mm_srli_si128(result,8));
    n+=3;
    p+=plan.consumed;
  }
}
}

#define _GNU_SOURCE
#include <errno.h>
#include <inttypes.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <time.h>
#include <unistd.h>

#ifndef MADV_COLLAPSE
#define MADV_COLLAPSE 25
#endif
enum {
  HUGE = 2 << 20,
  REGIONS = 64,
  N = REGIONS * HUGE / 4,
  BATCH = 4096,
  BATCHES = 32,
  EPOCHS = 32,
  EDGES = BATCH * BATCHES * EPOCHS
};
typedef struct {
  uint32_t u, v;
} Edge;
typedef struct {
  uint32_t tag;
  uint64_t age;
} Entry;
typedef struct {
  uint32_t *parent;
  int proxy, residue;
  uint64_t count[REGIONS], hist[4][REGIONS], tick;
  Entry l1[4], l2[16][8];
} State;
static void fail(const char *s) {
  perror(s);
  exit(1);
}
static uint64_t ns(void) {
  struct timespec t;
  if (clock_gettime(CLOCK_MONOTONIC_RAW, &t))
    fail("clock");
  return (uint64_t)t.tv_sec * 1000000000 + t.tv_nsec;
}
static uint32_t random32(uint32_t *s) {
  *s ^= *s << 13;
  *s ^= *s >> 17;
  *s ^= *s << 5;
  return *s;
}
static int hit(Entry *set, int ways, uint32_t tag, uint64_t t) {
  int victim = 0;
  for (int i = 0; i < ways; i++) {
    if (set[i].age && set[i].tag == tag) {
      set[i].age = t;
      return 1;
    }
    if (set[i].age < set[victim].age)
      victim = i;
  }
  set[victim] = (Entry){tag, t};
  return 0;
}
static inline void observe(State *s, uint32_t vertex) {
  if (s->proxy < 0)
    return;
  uint32_t region = vertex / (HUGE / 4);
  if (!s->proxy) {
    s->count[region]++;
    return;
  }
  uintptr_t page = (uintptr_t)&s->parent[vertex] >> 12;
  if ((int)(page & 15) != s->residue)
    return;
  uint64_t t = ++s->tick;
  if (!hit(s->l1, 4, page, t) && !hit(s->l2[(page >> 4) & 15], 8, page, t))
    s->count[region]++;
}
static inline uint32_t root(State *s, uint32_t u, int monitor) {
  for (;;) {
    if (monitor)
      observe(s, u);
    uint32_t v = s->parent[u];
    if (u == v)
      return u;
    if (monitor)
      observe(s, v);
    uint32_t w = s->parent[v];
    if (w != v) {
      if (monitor)
        observe(s, u);
      s->parent[u] = w;
    }
    u = w;
  }
}
static inline void connect(State *s, Edge e, int monitor) {
  uint32_t a = root(s, e.u, monitor), b = root(s, e.v, monitor);
  if (a != b) {
    if (a < b) {
      uint32_t tmp = a;
      a = b;
      b = tmp;
    }
    if (monitor)
      observe(s, a);
    s->parent[a] = b;
  }
}
static int by_time(const void *a, const void *b) {
  uint64_t x = *(const uint64_t *)a, y = *(const uint64_t *)b;
  return (x > y) - (x < y);
}
static void *map(size_t n) {
  void *p =
      mmap(NULL, n, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
  if (p == MAP_FAILED)
    fail("mmap");
  return p;
}
static size_t huge_kb(void *start, size_t size) {
  FILE *f = fopen("/proc/self/smaps", "r");
  if (!f)
    fail("smaps");
  char line[512];
  uintptr_t a, b, lo = (uintptr_t)start, hi = lo + size;
  int inside = 0;
  size_t total = 0, kb;
  while (fgets(line, sizeof line, f)) {
    if (sscanf(line, "%" SCNxPTR "-%" SCNxPTR, &a, &b) == 2)
      inside = a >= lo && b <= hi;
    else if (inside && sscanf(line, "AnonHugePages: %zu kB", &kb) == 1)
      total += kb;
  }
  fclose(f);
  return total;
}
static void apply(State *s, int epoch, unsigned char *active, int *changes) {
  uint64_t score[REGIONS] = {0};
  unsigned char wanted[REGIONS] = {0};
  memcpy(s->hist[epoch % 4], s->count, sizeof s->count);
  for (int r = 0; r < REGIONS; r++) {
    if (!s->proxy)
      score[r] = s->count[r];
    else
      for (int j = 0; j < 4; j++)
        score[r] += s->hist[j][r];
  }
  memset(s->count, 0, sizeof s->count);
  for (int j = 0; j < REGIONS / 20; j++) {
    int best = -1;
    for (int r = 0; r < REGIONS; r++)
      if (!wanted[r] && (best < 0 || score[r] > score[best]))
        best = r;
    wanted[best] = 1;
  }
  for (int pass = 0; pass < 2; pass++)
    for (int r = 0; r < REGIONS; r++) {
      if (active[r] == wanted[r] || wanted[r] != pass)
        continue;
      void *dst = s->parent + (size_t)r * HUGE / 4;
      if (pass) {
        if (madvise(dst, HUGE, MADV_HUGEPAGE) ||
            madvise(dst, HUGE, MADV_COLLAPSE))
          fail("collapse");
      } else {
        void *copy = map(HUGE);
        if (madvise(copy, HUGE, MADV_NOHUGEPAGE))
          fail("nohuge");
        memcpy(copy, dst, HUGE);
        if (mremap(copy, HUGE, HUGE, MREMAP_MAYMOVE | MREMAP_FIXED, dst) ==
            MAP_FAILED)
          fail("demote");
      }
      active[r] = wanted[r];
      changes[pass]++;
    }
}
int main(int argc, char **argv) {
  int cost = argc == 5 && !strcmp(argv[4], "--cost");
  int burst_frequent = argc >= 2 && !strcmp(argv[1], "burst-frequent");
  int rare = argc >= 2 && (!strcmp(argv[1], "burst-rare") || !strcmp(argv[1], "continuous-rare"));
  int fixed = argc >= 2 && !strcmp(argv[1], "fixed");
  int epochs = argc >= 2 && !strcmp(argv[1], "profile-epochs");
  int profile = epochs || (argc >= 2 && !strcmp(argv[1], "profile"));
  if ((!cost && argc != 4) ||
      (!fixed && !profile && !rare && !burst_frequent && strcmp(argv[1], "access") && strcmp(argv[1], "proxy") &&
       strcmp(argv[1], "monitor-access") && strcmp(argv[1], "monitor-proxy") &&
       strcmp(argv[1], "burst") && strcmp(argv[1], "reference")))
    return 2;
  if (sysconf(_SC_PAGESIZE) != 4096)
    return 2;
  State s = {0};
  s.proxy = !strcmp(argv[1], "reference") ? -1 : !strcmp(argv[1], "proxy");
  int legacy_burst = !strcmp(argv[1], "burst");
  int burst = legacy_burst || burst_frequent || !strcmp(argv[1], "burst-rare");
  if (burst || rare)
    s.proxy = 1;
  int monitor_only = !strncmp(argv[1], "monitor-", 8);
  if (monitor_only)
    s.proxy = !strcmp(argv[1], "monitor-proxy");
  if (fixed) s.proxy = -1;
  s.residue = fixed ? 0 : atoi(argv[2]);
  if (s.residue < 0 || s.residue > 15)
    return 2;
  size_t bytes = (size_t)N * 4;
  /* Keep guard mappings to make the arena boundaries visible in smaps. */
  uintptr_t raw = (uintptr_t)map(bytes + 3 * HUGE);
  s.parent = (uint32_t *)((raw + 2 * HUGE - 1) & ~(uintptr_t)(HUGE - 1));
  if (madvise(s.parent, bytes, MADV_NOHUGEPAGE))
    fail("nohuge");
  for (uint32_t i = 0; i < N; i++)
    s.parent[i] = i;
  Edge *edges = map(sizeof(Edge) * EDGES);
  uint32_t seed = 12345;
  int kron = !strcmp(argv[3], "kron");
  if (!kron && strcmp(argv[3], "shifting"))
    return 2;
  for (int i = 0; i < EDGES; i++) {
    if (kron) {
      uint32_t u = 0, v = 0;
      for (int bit = 0; bit < 25; bit++) {
        uint32_t r = random32(&seed) % 100;
        u = (u << 1) | (r >= 76);
        v = (v << 1) | ((r >= 57 && r < 76) || r >= 95);
      }
      edges[i] = (Edge){(u * 2654435761u + 12345u) % N,
                        (v * 2654435761u + 12345u) % N};
      continue;
    }
    uint32_t u = random32(&seed) % N, v = random32(&seed) % N;
    /* Half the edges concentrate their first endpoint in four regions.
       Move that group every four epochs. Low six bits partition components. */
    if (i & 1)
      u = (u % (4 * HUGE / 4) + (i / (4 * BATCH * BATCHES)) * 4 * (HUGE / 4)) %
          N;
    edges[i] = (Edge){u, (v & ~63u) | (u & 63u)};
  }
  if (huge_kb(s.parent, bytes) != 0)
    return 3;
  if (profile) {
    uint64_t walks[EPOCHS][REGIONS] = {0};
    for (int residue = 0; residue < 16; residue++) {
      State shadow = {.parent = s.parent, .proxy = 1, .residue = residue};
      for (uint32_t i = 0; i < N; i++) s.parent[i] = i;
      for (int ep = 0; ep < EPOCHS; ep++) {
        int first = ep * BATCHES * BATCH;
        for (int i = first; i < first + BATCHES * BATCH; i++)
          connect(&shadow, edges[i], 1);
        for (int r = 0; r < REGIONS; r++)
          walks[ep][r] += shadow.count[r];
        memset(shadow.count, 0, sizeof shadow.count);
      }
    }
    for (int r = 0; r < REGIONS; r++) {
      uint64_t total = 0;
      for (int ep = 0; ep < EPOCHS; ep++) {
        total += walks[ep][r];
        if (epochs) printf("%d,%d,%" PRIu64 "\n", ep, r, walks[ep][r]);
      }
      if (!epochs) printf("%d,%" PRIu64 "\n", r, total);
    }
    return 0;
  }
  unsigned char active[REGIONS] = {0};
  int changes[2] = {0}, n = 0;
  uint64_t latency[EPOCHS * BATCHES], total = 0, policy_ns = 0;
  uint64_t processing[EPOCHS * BATCHES];
  size_t expected = 0;
  if (fixed) {
    char *end;
    uint64_t mask = strtoull(argv[2], &end, 16);
    if (*end || __builtin_popcountll(mask) != REGIONS/20) return 2;
    for (int r = 0; r < REGIONS; r++) if ((mask >> r) & 1) {
      void *start = s.parent + (size_t)r * HUGE/4;
      if (madvise(start,HUGE,MADV_HUGEPAGE) || madvise(start,HUGE,MADV_COLLAPSE)) fail("fixed collapse");
      expected += HUGE/1024;
    }
    if (huge_kb(s.parent, bytes) != expected) return 3;
  }
  for (int ep = 0; ep < EPOCHS; ep++) {
    for (int b = 0; b < BATCHES; b++) {
      uint64_t switch_ns = 0;
      uint64_t t = ns();
      if (ep && !b && monitor_only)
        memset(s.count, 0, sizeof s.count);
      int decision = rare ? (ep % 8 == 1) : (!legacy_burst || ep % 8 == 0);
      if (ep && !b && rare && !decision) {
        memcpy(s.hist[(ep-1)%4], s.count, sizeof s.count);
        memset(s.count, 0, sizeof s.count);
      }
      if (ep && !b && s.proxy >= 0 && !monitor_only && decision) {
        apply(&s, (legacy_burst ? ep / 8 : ep) - 1, active, changes);
        switch_ns = ns() - t;
        policy_ns += switch_ns;
        expected = (REGIONS / 20) * (HUGE / 1024);
      }
      int first = (ep * BATCHES + b) * BATCH;
      if (s.proxy >= 0 && (!burst || b == (ep * 7) % BATCHES)) {
        for (int i = first; i < first + BATCH; i++)
          connect(&s, edges[i], 1);
      } else {
        for (int i = first; i < first + BATCH; i++)
          connect(&s, edges[i], 0);
      }
      latency[n] = ns() - t;
      processing[n] = latency[n] - switch_ns;
      total += latency[n++];
    }
    if (huge_kb(s.parent, bytes) != expected) {
      fprintf(stderr, "THP verification failed at epoch %d\n", ep);
      return 3;
    }
  }
  uint64_t hash = 1469598103934665603ull;
  for (int i = 0; i < N; i++)
    hash = (hash ^ s.parent[i]) * 1099511628211ull;
  qsort(latency, n, sizeof *latency, by_time);
  printf("%s,%s,%d,%.6f,%.6f,%.6f,%d,%d,%016" PRIx64, argv[3], argv[1],
         s.residue, EDGES * 1000.0 / total,
         latency[(99 * n + 99) / 100 - 1] / 1e6, policy_ns / 1e6, changes[1],
         changes[0], hash);
  if (cost) {
    qsort(processing, n, sizeof *processing, by_time);
    printf(",%.6f,%.6f", total / 1e6,
           processing[(99 * n + 99) / 100 - 1] / 1e6);
  }
  puts("");
}

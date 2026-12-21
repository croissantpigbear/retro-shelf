#include <stdio.h>
#include <stdlib.h>
#include "rc_hash.h"
int main(int argc, char **argv) {
  char hash[33];
  if (argc < 3) return 2;
  rc_hash_init_default_cdreader();
  if (rc_hash_generate_from_file(hash, atoi(argv[1]), argv[2])) { printf("%s\n", hash); return 0; }
  printf("-\n"); return 1;
}

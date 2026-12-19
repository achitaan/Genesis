// Low-RSS fork parent. This avoids inheriting Python's high-water mark.
#define _GNU_SOURCE
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/resource.h>
#include <sys/wait.h>
#include <unistd.h>
int main(int argc, char **argv) {
  if (argc < 4)
    return 2;
  int status;
  struct rusage usage;
  pid_t pid = fork();
  if (pid == 0) {
    if (!freopen(argv[1], "wb", stdout))
      _exit(126);
    execv(argv[3], argv + 3);
    _exit(127);
  }
  if (pid < 0)
    return 3;
  if (atoi(argv[2])) {
    printf("%d\n", pid);
    fflush(stdout);
    (void)getchar();
    kill(pid, SIGTERM);
  }
  if (wait4(pid, &status, 0, &usage) != pid)
    return 4;
  if (atoi(argv[2]) ? (!WIFSIGNALED(status) || WTERMSIG(status) != SIGTERM)
                    : status != 0)
    return 5;
  printf("%ld\n", usage.ru_maxrss);
}

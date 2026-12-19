// Fork from a small supervisor to avoid counting the Python fixture
// generator's resident set in every child high-water mark.
#define _GNU_SOURCE
#include <stdio.h>
#include <sys/resource.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>
int main(int argc,char **argv) {
    if (argc!=4) return 2;
    struct timespec start,end;
    struct rusage usage;
    int status;
    clock_gettime(CLOCK_MONOTONIC,&start);
    pid_t pid=fork();
    if (pid==0) {
        if (!freopen(argv[3],"wb",stdout)) _exit(126);
        execl(argv[1],argv[1],argv[2],(char *)0);
        _exit(127);
    }
    if (pid<0 || wait4(pid,&status,0,&usage)!=pid || status!=0) return 1;
    clock_gettime(CLOCK_MONOTONIC,&end);
    double ms=1000.0*(end.tv_sec-start.tv_sec)+(end.tv_nsec-start.tv_nsec)/1e6;
    printf("%.6f %ld\n",ms,usage.ru_maxrss);
}

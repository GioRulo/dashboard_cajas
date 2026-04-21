#define _GNU_SOURCE
#include <sys/socket.h>
#include <netdb.h>
#include <netinet/in.h>
#include <arpa/inet.h>
#include <string.h>
#include <dlfcn.h>
#include <stdlib.h>
#include <stdio.h>

static int (*real_getaddrinfo)(const char*, const char*,
    const struct addrinfo*, struct addrinfo**) = NULL;

static int (*real_connect)(int, const struct sockaddr*, socklen_t) = NULL;

/* ---- getaddrinfo override ---- */
int getaddrinfo(const char *node, const char *service,
                const struct addrinfo *hints, struct addrinfo **res) {
    if (!real_getaddrinfo)
        real_getaddrinfo = dlsym(RTLD_NEXT, "getaddrinfo");

    const char *h = getenv("DNS_OVERRIDE_HOST");
    const char *d = getenv("DNS_OVERRIDE_DEST");

    if (node && h && strcmp(node, h) == 0) {
        fprintf(stderr, "[DNS_OVERRIDE] getaddrinfo %s → %s\n", node, d ? d : "127.0.0.1");
        fflush(stderr);
        return real_getaddrinfo(d ? d : "127.0.0.1", service, hints, res);
    }
    return real_getaddrinfo(node, service, hints, res);
}

/* ---- connect override (versioned via version.map) ---- */
/*
 * Redirect any outbound TCP connection to port 1433 on a non-loopback
 * address to 127.0.0.1:1433 (the SSH tunnel).  This intercepts both
 * the initial attempt AND any fallback the ODBC driver may attempt
 * after receiving a cached or redirected IP from Azure SQL Gateway.
 */
static int do_connect(int sockfd, const struct sockaddr *addr, socklen_t addrlen) {
    if (!real_connect)
        real_connect = dlsym(RTLD_NEXT, "connect");

    if (addr && addr->sa_family == AF_INET) {
        struct sockaddr_in a = *(struct sockaddr_in *)addr;
        uint32_t ip = ntohl(a.sin_addr.s_addr);
        int port    = ntohs(a.sin_port);

        if (port == 1433 && (ip & 0xFF000000) != 0x7F000000) {
            char orig[INET_ADDRSTRLEN];
            inet_ntop(AF_INET, &a.sin_addr, orig, sizeof(orig));
            fprintf(stderr, "[DNS_OVERRIDE] connect %s:1433 → 127.0.0.1:1433\n", orig);
            fflush(stderr);
            a.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
            return real_connect(sockfd, (struct sockaddr *)&a, addrlen);
        }
    }
    return real_connect(sockfd, addr, addrlen);
}

/* Unversioned – catches most callers */
__attribute__((visibility("default")))
int connect(int sockfd, const struct sockaddr *addr, socklen_t addrlen) {
    return do_connect(sockfd, addr, addrlen);
}

#pragma once
/* lwIP's settings. Only the net task and the functions in net.c call lwIP, always with
 * preemption off, so it needs no locks of its own. All its memory is fixed: whatever
 * arrives from the network, the rest of the kernel keeps its own. */
#define NO_SYS 1
#define SYS_LIGHTWEIGHT_PROT 0
#define LWIP_NETCONN 0
#define LWIP_SOCKET 0
#define LWIP_IPV4 1
#define LWIP_IPV6 0
#define LWIP_DHCP 1
#define LWIP_DHCP_DOES_ACD_CHECK 0            /* takes seconds */
#define LWIP_DNS 1
#define LWIP_RAW 1
#define LWIP_NETIF_HOSTNAME 1
#define LWIP_STATS 0
#define LWIP_SINGLE_NETIF 0
#define LWIP_HAVE_LOOPIF 1
#define LWIP_NETIF_LOOPBACK 1
#define LWIP_LOOPBACK_MAX_PBUFS 64

#define MEM_ALIGNMENT 4
#define MEM_SIZE (512 * 1024)
#define MEMP_NUM_TCP_PCB 64
#define MEMP_NUM_TCP_PCB_LISTEN 16
#define MEMP_NUM_UDP_PCB 24
#define MEMP_NUM_RAW_PCB 8
#define MEMP_NUM_TCP_SEG 512
#define MEMP_NUM_PBUF 256
#define PBUF_POOL_SIZE 128
#define PBUF_POOL_BUFSIZE 1536

#define TCP_MSS 1460
#define TCP_WND NET_BUFFER
#define TCP_SND_BUF (16 * TCP_MSS)
#define TCP_SND_QUEUELEN 64
#define TCP_OOSEQ_MAX_PBUFS 32
#define TCP_LISTEN_BACKLOG 1
#define SO_REUSE 1                      /* a port is free again although old connections to it still end */
#define LWIP_TCP_KEEPALIVE 1
#define DNS_TABLE_SIZE 16
#define DNS_MAX_SERVERS 2

/* Sequence numbers that nobody outside can guess. */
struct tcp_pcb;
#define LWIP_HOOK_FILENAME "net/hooks.h"
#define LWIP_HOOK_TCP_ISN(ip, port, ip2, port2) random_u32()

/* The network: lwIP does the protocols, e1000.c moves the packets, and this connects
 * them to programs and to the folder /net.
 *
 * Connections are kept here, not in the programs, so a program that is killed leaves
 * nothing behind. Data that arrives is copied to a buffer of the connection's own: one
 * that isn't read holds up nobody else.
 *
 * /net/status tells how the network is. Each connection is a folder in /net with a file
 * contents; deleting the folder closes it. A folder made by hand, with the line
 * "to: host port" in contents, becomes a connection: what is added to its file "out" is
 * sent, and what arrives is added to "in". */
#include "lwip/dhcp.h"
#include "lwip/dns.h"
#include "lwip/etharp.h"
#include "lwip/icmp.h"
#include "lwip/inet_chksum.h"
#include "lwip/init.h"
#include "lwip/raw.h"
#include "lwip/tcp.h"
#include "lwip/timeouts.h"
#include "lwip/udp.h"
#include "kernel.h"

#define MAX_CONNECTIONS 48
#define MAX_EACH 16                             /* for one program */
#define BACKLOG 8
#define HAND (-1)                               /* owner: made by hand, in /net */
#define FOLDER_CAP (NAME_CAP + 8)

struct connection {
    int owner;                                  /* pid, HAND, or 0: unused */
    volatile bool orphan;                       /* its program has ended */
    int kind;
    union { struct tcp_pcb *tcp; struct udp_pcb *udp; struct raw_pcb *raw; void *pcb; };
    bool connecting, connected, listening, ended, bound;
    int error;
    uint8_t *data;                              /* received: a ring of NET_BUFFER bytes */
    uint32_t first, count;
    int waiting[BACKLOG], waiting_count;        /* accepted, for the program to take */
    int parent;                                 /* the listener this belongs to until then; -1: none */
    ip_addr_t to;
    uint16_t to_port;
    uint32_t received, sent, shown;
    /* the folder */
    char folder[FOLDER_CAP];                    /* "" until it is made */
    char host[128];                             /* HAND: still to be looked up */
    char *out;                                  /* HAND: not sent yet */
    size_t out_size, out_sent;
};
struct datagram { uint32_t size, ip; uint32_t port; };

static struct connection connections[MAX_CONNECTIONS];
static struct netif card;
static bool card_there, started;
static volatile bool packets;                   /* have arrived */
static uint8_t mac[6];

u32_t sys_now(void) { return (uint32_t)(uptime_us() / 1000); }

/* ---- the card, as lwIP sees it ---- */
static void arrived(void) {
    packets = true;
    task_wake(&card_there);
}

static err_t transmit(struct netif *n, struct pbuf *p) {
    (void)n;
    uint8_t *to = card_buffer();
    if (!to || p->tot_len > 1514) return ERR_IF;
    pbuf_copy_partial(p, to, p->tot_len, 0);
    size_t size = p->tot_len;
    if (size < 60) { memset(to + size, 0, 60 - size); size = 60; }
    card_send(size);
    return ERR_OK;
}

static err_t card_setup(struct netif *n) {
    n->name[0] = 'e'; n->name[1] = 'n';
    n->hostname = "planpi";
    n->output = etharp_output;
    n->linkoutput = transmit;
    n->mtu = 1500;
    n->hwaddr_len = 6;
    memcpy(n->hwaddr, mac, 6);
    n->flags = NETIF_FLAG_BROADCAST | NETIF_FLAG_ETHARP | NETIF_FLAG_ETHERNET;
    return ERR_OK;
}

/* ---- connections; all with preemption off ---- */
static struct connection *mine(int h) {
    if (h < 0 || h >= MAX_CONNECTIONS) return NULL;
    struct connection *c = &connections[h];
    return c->owner && !c->orphan && (c->owner == task_pid() || c->owner == HAND) && c->parent < 0 ? c : NULL;
}

bool net_owns(int h) { return mine(h) && connections[h].owner == task_pid(); }

static int errno_of(err_t e) {
    switch (e) {
    case ERR_OK: return 0;
    case ERR_MEM: case ERR_BUF: return NET_NO_MEMORY;
    case ERR_TIMEOUT: return NET_TIMEOUT;
    case ERR_RTE: case ERR_IF: return NET_UNREACHABLE;
    case ERR_USE: return NET_IN_USE;
    case ERR_ABRT: return NET_ABORTED;
    case ERR_RST: return NET_RESET;
    case ERR_CLSD: case ERR_CONN: return NET_NOT_CONNECTED;
    default: return NET_INVALID;
    }
}

static void ring_put(struct connection *c, const void *data, uint32_t size) {
    uint32_t at = (c->first + c->count) % NET_BUFFER, n = NET_BUFFER - at;
    if (n > size) n = size;
    memcpy(c->data + at, data, n);
    memcpy(c->data, (const char *)data + n, size - n);
    c->count += size;
}

static void ring_look(const struct connection *c, uint32_t skip, void *data, uint32_t size) {
    uint32_t at = (c->first + skip) % NET_BUFFER, n = NET_BUFFER - at;
    if (n > size) n = size;
    memcpy(data, c->data + at, n);
    memcpy((char *)data + n, c->data, size - n);
}

static void ring_drop(struct connection *c, uint32_t size) {
    c->first = (c->first + size) % NET_BUFFER;
    c->count -= size;
}

static int allocate(int owner, int kind) {
    int free = -1, used = 0;
    for (int i = MAX_CONNECTIONS - 1; i >= 0; i--) {
        if (!connections[i].owner) free = i;
        else if (connections[i].owner == owner) used++;
    }
    if (free < 0 || used >= MAX_EACH) return NET_TOO_MANY;
    uint8_t *data = kmalloc(NET_BUFFER);
    if (!data) return NET_NO_MEMORY;
    connections[free] = (struct connection){ .owner = owner, .kind = kind, .data = data, .parent = -1 };
    return free;
}

/* Lets go of what lwIP has of it. */
static void detach(struct connection *c, bool abort) {
    if (!c->pcb) return;
    if (c->kind == NET_UDP) udp_remove(c->udp);
    if (c->kind == NET_PING) raw_remove(c->raw);
    if (c->kind == NET_TCP) {
        struct tcp_pcb *p = c->tcp;
        tcp_arg(p, NULL);
        if (!c->listening) { tcp_recv(p, NULL); tcp_sent(p, NULL); tcp_err(p, NULL); }
        else tcp_accept(p, NULL);
        if (abort && !c->listening) tcp_abort(p);
        else if (tcp_close(p) != ERR_OK) tcp_abort(p);
    }
    c->pcb = NULL;
}

static void folder_path(const struct connection *c, const char *file, char path[PATH_CAP]) {
    ksnprintf(path, PATH_CAP, "/net/%s%s", c->folder, file);
}

static void release(int h, bool abort) {
    struct connection *c = &connections[h];
    if (!c->owner) return;
    detach(c, abort);
    for (int i = 0; i < c->waiting_count; i++) release(c->waiting[i], true);
    if (c->folder[0] && c->owner != HAND) {
        char path[PATH_CAP];
        folder_path(c, "", path);
        fs_remove(path);
    }
    kfree(c->data);
    kfree(c->out);
    memset(c, 0, sizeof *c);
}

static err_t on_receive(void *arg, struct tcp_pcb *pcb, struct pbuf *p, err_t e) {
    struct connection *c = arg;
    (void)pcb; (void)e;
    if (!c) { if (p) { tcp_recved(pcb, p->tot_len); pbuf_free(p); } return ERR_OK; }
    task_wake(&activity);
    if (!p) { c->ended = true; return ERR_OK; }
    if (p->tot_len > NET_BUFFER - c->count) return ERR_MEM;     /* lwIP offers it again */
    for (struct pbuf *q = p; q; q = q->next) ring_put(c, q->payload, q->len);
    c->received += p->tot_len;
    pbuf_free(p);
    return ERR_OK;
}

static err_t on_sent(void *arg, struct tcp_pcb *pcb, u16_t n) {
    (void)arg; (void)pcb; (void)n;
    task_wake(&activity);
    return ERR_OK;
}

static void on_error(void *arg, err_t e) {      /* the pcb is gone already */
    struct connection *c = arg;
    if (!c) return;
    c->pcb = NULL;
    c->error = c->connecting && e == ERR_RST ? NET_REFUSED : c->connecting && e == ERR_ABRT ? NET_TIMEOUT : errno_of(e);
    c->connecting = c->connected = false;
    c->ended = true;
    task_wake(&activity);
}

static err_t on_connected(void *arg, struct tcp_pcb *pcb, err_t e) {
    struct connection *c = arg;
    (void)pcb; (void)e;
    if (c) { c->connecting = false; c->connected = true; }
    task_wake(&activity);
    return ERR_OK;
}

static void attach(int h, struct tcp_pcb *p) {
    struct connection *c = &connections[h];
    c->tcp = p;
    tcp_arg(p, c);
    tcp_recv(p, on_receive);
    tcp_sent(p, on_sent);
    tcp_err(p, on_error);
}

static err_t on_accept(void *arg, struct tcp_pcb *pcb, err_t e) {
    struct connection *l = arg;
    if (e != ERR_OK || !pcb) return ERR_VAL;
    int h = l && !l->orphan && l->waiting_count < BACKLOG ? allocate(l->owner, NET_TCP) : -1;
    if (h < 0) { tcp_abort(pcb); return ERR_ABRT; }
    struct connection *c = &connections[h];
    attach(h, pcb);
    c->connected = true;
    c->to = pcb->remote_ip;
    c->to_port = pcb->remote_port;
    c->parent = l - connections;
    l->waiting[l->waiting_count++] = h;
    task_wake(&activity);
    return ERR_OK;
}

static void keep(struct connection *c, const struct pbuf *p, const ip_addr_t *from, uint16_t port) {
    struct datagram d = { p->tot_len, ip4_addr_get_u32(ip_2_ip4(from)), port };
    if (sizeof d + d.size > NET_BUFFER - c->count) return;      /* datagrams may get lost */
    ring_put(c, &d, sizeof d);
    for (const struct pbuf *q = p; q; q = q->next) ring_put(c, q->payload, q->len);
    c->received += d.size;
    task_wake(&activity);
}

static void on_datagram(void *arg, struct udp_pcb *pcb, struct pbuf *p, const ip_addr_t *from, u16_t port) {
    struct connection *c = arg;
    (void)pcb;
    if (!c->to_port || (ip_addr_eq(from, &c->to) && port == c->to_port)) keep(c, p, from, port);
    pbuf_free(p);
}

/* Echo replies, without their IP header; other programs' pings differ in the id. */
static u8_t on_echo(void *arg, struct raw_pcb *pcb, struct pbuf *p, const ip_addr_t *from) {
    (void)pcb;
    int header = p->len >= 20 ? (((uint8_t *)p->payload)[0] & 15) * 4 : 0;
    if (header < 20 || p->tot_len < header + 8 || pbuf_get_at(p, header) != ICMP_ER) return 0;
    pbuf_remove_header(p, header);
    keep(arg, p, from, 0);
    pbuf_add_header(p, header);
    return 0;                                   /* lwIP and the others may see it, too */
}

/* ---- for programs ---- */
static int open_for(int owner, int kind) {
    int h = allocate(owner, kind);
    if (h < 0) return h;
    struct connection *c = &connections[h];
    if (kind == NET_TCP) {
        struct tcp_pcb *p = tcp_new_ip_type(IPADDR_TYPE_V4);
        if (p) attach(h, p);
    } else if (kind == NET_UDP) {
        if ((c->udp = udp_new())) { ip_set_option(c->udp, SOF_BROADCAST); udp_recv(c->udp, on_datagram, c); }
    } else if ((c->raw = raw_new(IP_PROTO_ICMP))) raw_recv(c->raw, on_echo, c);
    if (c->pcb) return h;
    release(h, true);
    return NET_NO_MEMORY;
}

int net_open(int kind) {
    preempt_disable();
    int h = kind < NET_TCP || kind > NET_PING ? NET_INVALID : !started ? NET_AGAIN : open_for(task_pid(), kind);
    preempt_enable();
    return h;
}

static int connect_to(struct connection *c, uint32_t ip, uint16_t port) {
    if (c->connecting || c->connected || c->listening || c->error || !c->pcb) return c->error ? c->error : NET_INVALID;
    ip_addr_set_ip4_u32(&c->to, ip);
    c->to_port = port;
    if (c->kind != NET_TCP) { c->connected = true; return 0; }
    if (!ip || !port) return c->error = NET_REFUSED;
    if (!ip4_route(ip_2_ip4(&c->to))) return c->error = NET_UNREACHABLE;
    err_t e = tcp_connect(c->tcp, &c->to, port, on_connected);
    if (e != ERR_OK) return c->error = errno_of(e);
    c->connecting = true;
    return 0;
}

int net_connect(int h, uint32_t ip, uint16_t port) {
    preempt_disable();
    struct connection *c = mine(h);
    int r = c ? connect_to(c, ip, port) : NET_BAD;
    preempt_enable();
    return r;
}

int net_error(int h) {
    preempt_disable();
    struct connection *c = mine(h);
    int r = c ? c->error : NET_BAD;
    preempt_enable();
    return r;
}

/* Whether another program, or this one, waits for connections there. Old connections don't matter. */
static bool port_taken(int h, uint16_t port) {
    for (int i = 0; port && i < MAX_CONNECTIONS; i++) {
        const struct connection *c = &connections[i];
        if (i != h && c->owner && c->kind == NET_TCP && c->pcb && c->bound && !c->connected && !c->connecting && c->tcp->local_port == port) return true;
    }
    return false;
}

int net_bind(int h, uint32_t ip, uint16_t port) {
    ip_addr_t a;
    ip_addr_set_ip4_u32(&a, ip);
    preempt_disable();
    struct connection *c = mine(h);
    int r = !c ? NET_BAD : !c->pcb || c->connected || c->connecting || c->listening || c->kind == NET_PING ? NET_INVALID
        : c->kind == NET_TCP && port_taken(h, port) ? errno_of(ERR_USE) : 0;
    if (!r) {
        if (c->kind == NET_TCP) ip_set_option(c->tcp, SOF_REUSEADDR);
        r = errno_of(c->kind == NET_TCP ? tcp_bind(c->tcp, &a, port) : udp_bind(c->udp, &a, port));
    }
    if (!r) c->bound = true;
    preempt_enable();
    return r;
}

int net_listen(int h, int backlog) {
    preempt_disable();
    struct connection *c = mine(h);
    int r = !c ? NET_BAD : c->kind != NET_TCP || !c->pcb || !c->bound || c->connected || c->connecting ? NET_INVALID : 0;
    if (!r && !c->listening) {
        if (backlog < 1 || backlog > BACKLOG) backlog = BACKLOG;
        err_t e;
        struct tcp_pcb *l = tcp_listen_with_backlog_and_err(c->tcp, backlog, &e);
        if (l) {
            c->tcp = l;
            c->listening = true;
            tcp_arg(l, c);
            tcp_accept(l, on_accept);
        } else r = errno_of(e);
    }
    preempt_enable();
    return r;
}

int net_accept(int h) {
    preempt_disable();
    struct connection *c = mine(h);
    int r = !c ? NET_BAD : !c->listening ? NET_INVALID : NET_AGAIN;
    if (r == NET_AGAIN && c->waiting_count) {
        r = c->waiting[0];
        c->waiting_count--;
        memmove(c->waiting, c->waiting + 1, c->waiting_count * sizeof *c->waiting);
        connections[r].parent = -1;
    }
    preempt_enable();
    return r;
}

static int send_tcp(struct connection *c, const void *data, size_t size) {
    if (c->error) return c->error;
    if (c->connecting) return NET_AGAIN;
    if (!c->connected || !c->pcb) return NET_NOT_CONNECTED;
    if (size > tcp_sndbuf(c->tcp)) size = tcp_sndbuf(c->tcp);
    if (size > 0xFFFF) size = 0xFFFF;
    if (!size || tcp_sndqueuelen(c->tcp) >= TCP_SND_QUEUELEN - 8) return NET_AGAIN;
    err_t e = tcp_write(c->tcp, data, size, TCP_WRITE_FLAG_COPY);
    if (e == ERR_MEM) return NET_AGAIN;
    if (e != ERR_OK) return errno_of(e);
    tcp_output(c->tcp);
    c->sent += size;
    return size;
}

int net_send_to(int h, const void *data, size_t size, uint32_t ip, uint16_t port) {
    ip_addr_t a;
    ip_addr_set_ip4_u32(&a, ip);
    preempt_disable();
    struct connection *c = mine(h);
    int r = !c ? NET_BAD : c->kind == NET_TCP ? NET_INVALID : !c->pcb ? NET_NOT_CONNECTED : size > 1472 * 8 ? NET_TOO_LONG : 0;
    if (!r) {
        struct pbuf *p = pbuf_alloc(PBUF_TRANSPORT, size, PBUF_RAM);
        if (!p) r = NET_NO_MEMORY;
        else {
            if (size) pbuf_take(p, data, size);
            if (c->kind == NET_PING && size >= 8) {     /* data is a whole ICMP message */
                struct icmp_echo_hdr *e = p->payload;
                ICMPH_TYPE_SET(e, ICMP_ECHO);           /* and never another kind */
                ICMPH_CODE_SET(e, 0);
                e->chksum = 0;
                e->chksum = inet_chksum(p->payload, size);
            }
            err_t e = c->kind == NET_UDP ? udp_sendto(c->udp, p, &a, port) : size >= 8 ? raw_sendto(c->raw, p, &a) : ERR_VAL;
            pbuf_free(p);
            r = e == ERR_OK ? (int)size : errno_of(e);
            if (r > 0) c->sent += r;
        }
    }
    preempt_enable();
    return r;
}

int net_send(int h, const void *data, size_t size) {
    preempt_disable();
    struct connection *c = mine(h);
    int r = !c ? NET_BAD : c->kind == NET_TCP ? send_tcp(c, data, size) : !c->connected ? NET_NOT_CONNECTED : 1;
    uint32_t ip = c ? ip4_addr_get_u32(ip_2_ip4(&c->to)) : 0;
    uint16_t port = c ? c->to_port : 0;
    bool datagram = c && c->kind != NET_TCP && r > 0;
    preempt_enable();
    return datagram ? net_send_to(h, data, size, ip, port) : r;
}

static int receive(struct connection *c, void *buf, size_t size, bool stay, uint32_t *ip, uint16_t *port) {
    if (c->kind != NET_TCP) {
        struct datagram d;
        if (!c->count) return NET_AGAIN;
        ring_look(c, 0, &d, sizeof d);
        if (size > d.size) size = d.size;
        ring_look(c, sizeof d, buf, size);
        if (!stay) ring_drop(c, sizeof d + d.size);
        *ip = d.ip;
        *port = d.port;
        return size;
    }
    *ip = ip4_addr_get_u32(ip_2_ip4(&c->to));
    *port = c->to_port;
    if (!c->count) return c->error ? c->error : c->ended ? 0 : c->connected || c->connecting ? NET_AGAIN : NET_NOT_CONNECTED;
    if (size > c->count) size = c->count;
    ring_look(c, 0, buf, size);
    if (!stay) {
        ring_drop(c, size);
        if (c->pcb) tcp_recved(c->tcp, size);
    }
    return size;
}

int net_receive(int h, void *buf, size_t size, bool stay, uint32_t *ip, uint16_t *port) {
    preempt_disable();
    struct connection *c = mine(h);
    int r = c ? receive(c, buf, size, stay, ip, port) : NET_BAD;
    preempt_enable();
    return r;
}

int net_shutdown(int h) {                       /* nothing more will be sent */
    preempt_disable();
    struct connection *c = mine(h);
    int r = !c ? NET_BAD : c->kind != NET_TCP || !c->connected || !c->pcb ? NET_NOT_CONNECTED : errno_of(tcp_shutdown(c->tcp, 0, 1));
    preempt_enable();
    return r;
}

void net_close(int h) {
    preempt_disable();
    if (mine(h)) release(h, false);
    preempt_enable();
}

int net_ready(int h, int what) {
    preempt_disable();
    struct connection *c = mine(h);
    int r = !c ? what : 0;
    if (c) {
        if (c->count || c->ended || c->error || c->waiting_count) r |= NET_READABLE;
        if (c->kind != NET_TCP || c->error || (c->connected && c->pcb && tcp_sndbuf(c->tcp) && tcp_sndqueuelen(c->tcp) < TCP_SND_QUEUELEN - 8)) r |= NET_WRITABLE;
    }
    preempt_enable();
    return r & what;
}

/* Returns when the connection is ready, at the tick until, or for Ctrl-C. what is 0: at any news. */
void net_wait(int h, int what, bool forever, uint32_t until) {
    uint32_t f = irq_save();
    if ((!what || !net_ready(h, what)) && (forever || (int32_t)(until - uptime_ticks()) > 0) && !task_freezing() && !task_interrupted()) {
        if (forever) task_wait_on(&activity);
        else task_wait_until(&activity, until);
    }
    irq_restore(f);
}

int net_address(int h, bool other, uint32_t *ip, uint16_t *port) {
    preempt_disable();
    struct connection *c = mine(h);
    int r = !c ? NET_BAD : 0;
    *ip = *port = 0;
    if (c && other) {
        if (!c->connected) r = NET_NOT_CONNECTED;
        *ip = ip4_addr_get_u32(ip_2_ip4(&c->to));
        *port = c->to_port;
    } else if (c && c->pcb && c->kind == NET_TCP) {
        *ip = ip4_addr_get_u32(ip_2_ip4(&c->tcp->local_ip));
        *port = c->tcp->local_port;
    } else if (c && c->pcb && c->kind == NET_UDP) {
        *ip = ip4_addr_get_u32(ip_2_ip4(&c->udp->local_ip));
        *port = c->udp->local_port;
    }
    preempt_enable();
    return r;
}

/* ---- names ----
 * lwIP remembers the answers; a question is asked again until it has one. */
static struct { char name[DNS_MAX_NAME_LENGTH]; uint32_t at; } unknown[8];      /* names that don't exist */

static void on_name(const char *name, const ip_addr_t *ip, void *arg) {
    static int next;
    (void)arg;
    if (!ip) {
        strlcpy(unknown[next].name, name, sizeof unknown[0].name);
        unknown[next].at = uptime_ticks();
        next = (next + 1) % 8;
    }
    task_wake(&activity);
}

int net_lookup(const char *name, uint32_t *ip) {
    ip_addr_t a;
    size_t len = strlen(name);
    if (!len || len >= DNS_MAX_NAME_LENGTH) return NET_NO_NAME;
    preempt_disable();
    int r = 0;
    for (int i = 0; i < 8; i++)
        if (!strcmp(unknown[i].name, name) && uptime_ticks() - unknown[i].at < 5 * TIMER_HZ) r = NET_NO_NAME;
    if (!r) {
        bool soon = started && ip_addr_isany(&card.ip_addr) && uptime_ticks() < 15 * TIMER_HZ;      /* just started: no address yet */
        err_t e = !started || soon ? ERR_INPROGRESS : dns_gethostbyname(name, &a, on_name, NULL);
        r = e == ERR_OK ? 0 : e == ERR_INPROGRESS || e == ERR_MEM ? NET_AGAIN : NET_NO_NAME;
        if (r == NET_AGAIN && started && !ip_addr_isany(&card.ip_addr) && ip_addr_isany(dns_getserver(0))) r = NET_NO_NAME;
        if (!r) *ip = ip4_addr_get_u32(ip_2_ip4(&a));
    }
    preempt_enable();
    return r;
}

/* The net task does the rest: this may be an interrupt that came in the middle of lwIP. */
int net_count(int pid) {
    int n = 0;
    for (int i = 0; i < MAX_CONNECTIONS; i++) if (connections[i].owner == pid && !connections[i].orphan) n++;
    return n;
}

void net_program_ended(int pid) {
    bool any = false;
    for (int i = 0; i < MAX_CONNECTIONS; i++) if (connections[i].owner == pid) any = connections[i].orphan = true;
    if (any) arrived();
}

/* ---- the folder /net; only from the net task ---- */
static void address(char out[16], uint32_t ip) {
    ksnprintf(out, 16, "%u.%u.%u.%u", ip & 255, ip >> 8 & 255, ip >> 16 & 255, ip >> 24);
}

static void write_changed(const char *path, const char *text) {     /* leaves a file alone that says so already */
    size_t size, len = strlen(text);
    char *old = fs_read(path, &size);
    if (!old || size != len || memcmp(old, text, len)) fs_write(path, text, len, false);
    kfree(old);
}

static void show_status(bool on) {
    char text[400], ip[16], mask[16], gateway[16], name1[16], name2[16];
    preempt_disable();
    address(ip, ip4_addr_get_u32(netif_ip4_addr(&card)));
    address(mask, ip4_addr_get_u32(netif_ip4_netmask(&card)));
    address(gateway, ip4_addr_get_u32(netif_ip4_gw(&card)));
    address(name1, ip4_addr_get_u32(ip_2_ip4(dns_getserver(0))));
    address(name2, ip4_addr_get_u32(ip_2_ip4(dns_getserver(1))));
    bool have = !ip4_addr_isany(netif_ip4_addr(&card));
    preempt_enable();
    const char *state = !card_there ? "there is no network card" : !on ? "off" : !card_link() ? "the cable is out" : have ? "on" : "asking for an address";
    if (!card_there || !on || !have) ksnprintf(text, sizeof text, "state: %s\n", state);
    else ksnprintf(text, sizeof text, "state: %s\naddress: %s\nmask: %s\ngateway: %s\nnames: %s%s%s\ncard: %02x:%02x:%02x:%02x:%02x:%02x\n",
                   state, ip, mask, gateway, name1, strcmp(name2, "0.0.0.0") ? " " : "", strcmp(name2, "0.0.0.0") ? name2 : "",
                   mac[0], mac[1], mac[2], mac[3], mac[4], mac[5]);
    write_changed("/net/status", text);
}

static const char *state_of(const struct connection *c) {
    switch (c->error) {
    case 0: break;
    case NET_REFUSED: return "refused";
    case NET_TIMEOUT: return "no answer";
    case NET_UNREACHABLE: return "can't be reached";
    case NET_NO_NAME: return "no such host";
    default: return "broken";
    }
    return c->listening ? "listening" : c->host[0] ? "looking up" : c->connecting ? "connecting" : c->ended ? "closed" : c->connected ? "open" : "new";
}

/* The value of a line "name: value" at the start of a contents file. */
static bool property(const char *text, const char *name, char *out, size_t cap) {
    size_t len = strlen(name);
    while (*text && *text != '\n') {
        const char *end = text;
        while (*end && *end != '\n') end++;
        if ((size_t)(end - text) > len && !memcmp(text, name, len) && text[len] == ':') {
            const char *from = text + len + 1;
            while (*from == ' ') from++;
            size_t n = 0;
            for (; from < end && n + 1 < cap; from++) out[n++] = *from;
            while (n && out[n - 1] == ' ') n--;
            out[n] = 0;
            return true;
        }
        text = *end ? end + 1 : end;
    }
    return false;
}

static void show_program(struct connection *c) {
    char path[PATH_CAP], text[300], ip[16], name[16] = "";
    struct task t;
    uint32_t news = c->received + c->sent * 3 + c->connected + c->connecting * 2 + c->ended * 4 - c->error * 8 + c->listening * 16 + c->to_port + 1;
    if (c->shown == news) return;
    for (int i = 0; i < MAX_TASKS; i++) if (task_info(i, &t) && t.pid == c->owner) strlcpy(name, t.name, sizeof name);
    if (!c->folder[0]) {
        for (int i = 1; !c->folder[0]; i++) {
            ksnprintf(c->folder, sizeof c->folder, "%s %d", name[0] ? name : "program", i);
            folder_path(c, "", path);
            if (fs_stat(path) != FS_NONE) c->folder[0] = 0;
        }
        fs_mkdir(path);
    }
    c->shown = news;
    address(ip, ip4_addr_get_u32(ip_2_ip4(&c->to)));
    uint16_t port = c->to_port;
    if (c->listening) port = c->tcp->local_port;
    ksnprintf(text, sizeof text, "%s: %s %u\nkind: %s\nstate: %s\nreceived: %u\nsent: %u\npid: %d\n", c->listening ? "at" : "to",
              ip, port, c->kind == NET_TCP ? "tcp" : c->kind == NET_UDP ? "udp" : "ping", state_of(c), c->received, c->sent, c->owner);
    folder_path(c, "/contents", path);
    fs_write(path, text, strlen(text), false);
}

/* Puts the state into the contents file and leaves the other lines alone. */
static void show_hand(struct connection *c) {
    char path[PATH_CAP], now[32];
    size_t size;
    const char *state = state_of(c);
    folder_path(c, "/contents", path);
    char *text = fs_read(path, &size);
    if (text && !(property(text, "state", now, sizeof now) && !strcmp(now, state))) {
        char *fresh = kmalloc(size + 40);
        if (fresh) {
            size_t n = 0;
            bool head = true;
            for (const char *s = text; *s;) {
                const char *end = s;
                while (*end && *end != '\n') end++;
                if (*end) end++;
                if (*s == '\n') head = false;
                if (!head || memcmp(s, "state:", end - s < 6 ? end - s : 6)) { memcpy(fresh + n, s, end - s); n += end - s; }
                if (head && fresh[n ? n - 1 : 0] != '\n' && n) fresh[n++] = '\n';
                if (s == text) n += ksnprintf(fresh + n, 30, "state: %s\n", state);
                s = end;
            }
            fs_replace(path, text, size, fresh, n);
            kfree(fresh);
        }
    }
    kfree(text);
}

/* A folder that isn't a connection yet: is it meant to be one? */
static void adopt(const char *name) {
    char path[PATH_CAP], to[160], ignored[8];
    size_t size;
    ksnprintf(path, sizeof path, "/net/%s/contents", name);
    char *text = fs_read(path, &size);
    bool wanted = text && property(text, "to", to, sizeof to) && !property(text, "state", ignored, sizeof ignored) && !property(text, "pid", ignored, sizeof ignored);
    kfree(text);
    if (!wanted) return;
    char *p = to + strlen(to);
    uint32_t port = 0, place = 1;
    while (p > to && p[-1] >= '0' && p[-1] <= '9' && place < 100000) port += (*--p - '0') * place, place *= 10;
    bool ok = p > to && (p[-1] == ' ' || p[-1] == ':') && port && port < 65536;
    while (p > to && (p[-1] == ' ' || p[-1] == ':')) *--p = 0;
    preempt_disable();
    int h = open_for(HAND, NET_TCP);
    if (h >= 0) {
        struct connection *c = &connections[h];
        strlcpy(c->folder, name, sizeof c->folder);
        strlcpy(c->host, to, sizeof c->host);
        c->to_port = port;
        if (!ok || !*to) { c->error = NET_INVALID; c->host[0] = 0; }
    }
    preempt_enable();
}

/* Moves data between a connection made by hand and its files. */
static void serve(struct connection *c) {
    char path[PATH_CAP];
    if (c->host[0] && !c->error) {
        uint32_t ip;
        int r = net_lookup(c->host, &ip);
        if (r != NET_AGAIN) {
            c->host[0] = 0;
            preempt_disable();
            if (r) c->error = r;
            else connect_to(c, ip, c->to_port);
            preempt_enable();
        }
    }
    if (!c->out && c->connected) {
        folder_path(c, "/out", path);
        preempt_disable();
        if (fs_stat(path) > 0 && (c->out = fs_read(path, &c->out_size))) { c->out_sent = 0; fs_remove(path); }
        preempt_enable();
    }
    preempt_disable();
    while (c->out) {
        int n = send_tcp(c, c->out + c->out_sent, c->out_size - c->out_sent);
        if (n > 0) c->out_sent += n;
        if (n == NET_AGAIN) break;
        if (n < 0 || c->out_sent == c->out_size) { kfree(c->out); c->out = NULL; }
    }
    preempt_enable();
    folder_path(c, "/in", path);
    if (c->count && fs_stat(path) < 1 << 20) {
        static char data[4096];
        uint32_t ip;
        uint16_t port;
        int n = receive(c, data, sizeof data, true, &ip, &port);
        if (n > 0 && fs_write(path, data, n, true)) {
            preempt_disable();
            receive(c, data, n, false, &ip, &port);
            preempt_enable();
        }
    }
}

static void update_folder(void) {
    char path[PATH_CAP];
    for (int i = 0; i < MAX_CONNECTIONS; i++) {
        struct connection *c = &connections[i];
        if (!c->owner || c->orphan || c->parent >= 0) continue;
        if (c->folder[0]) {
            folder_path(c, "", path);
            if (fs_stat(path) != FS_DIR) {      /* somebody deleted it */
                preempt_disable();
                if (c->owner == HAND) release(i, true);
                else if (!c->error) { detach(c, true); c->connected = c->connecting = c->listening = false; c->ended = true; c->error = NET_ABORTED; c->shown = 0; c->folder[0] = 0; task_wake(&activity); }
                preempt_enable();
                continue;
            }
        }
        if (c->owner == HAND) { serve(c); show_hand(c); }
        else { preempt_disable(); if (c->owner && !c->orphan) show_program(c); preempt_enable(); }
    }
    char *names = fs_list("/net");
    for (char *name = names, *end; name && *name; name = end + 1) {
        for (end = name; *end != '\n'; end++) { }
        *end = 0;
        bool known = false;
        for (int i = 0; i < MAX_CONNECTIONS; i++) if (connections[i].owner && !strcmp(connections[i].folder, name)) known = true;
        if (!known) adopt(name);
    }
    kfree(names);
}

/* ---- the task ---- */
static void take_packets(void) {
    static uint8_t frame[2048] __attribute__((aligned(4)));
    for (int i = 0; i < 64; i++) {
        preempt_disable();
        size_t size = card_receive(frame);
        struct pbuf *p = size ? pbuf_alloc(PBUF_RAW, size, PBUF_POOL) : NULL;
        if (p) {
            pbuf_take(p, frame, size);
            if (card.input(p, &card) != ERR_OK) pbuf_free(p);
        }
        preempt_enable();
        if (!size) return;
    }
    packets = true;                             /* more to do, after the others had a turn */
}

void net_task(void *arg) {
    (void)arg;
    fs_mkdir_owned("/net", OWNER_KERNEL);
    lwip_init();
    card_there = card_open(mac, arrived);
    if (card_there) {
        netif_add(&card, IP4_ADDR_ANY4, IP4_ADDR_ANY4, IP4_ADDR_ANY4, NULL, card_setup, netif_input);
        netif_set_default(&card);
        netif_set_up(&card);
    }
    started = true;
    bool on = false;
    uint32_t seen_settings = 0, seen_net = 0, shown = 0;
    for (;;) {
        packets = false;
        if (card_there) take_packets();
        preempt_disable();
        netif_poll_all();                       /* what programs here send each other */
        sys_check_timeouts();
        for (int i = 0; i < MAX_CONNECTIONS; i++) if (connections[i].orphan) release(i, false);
        preempt_enable();

        uint32_t now_settings = fs_changes("/home/settings/general");
        if (card_there && (now_settings != seen_settings || on != (netif_is_up(&card) && netif_is_link_up(&card)) || card_link() != on)) {
            char value[8];
            seen_settings = now_settings;
            bool want = !(setting("network", value, sizeof value) && !strcmp(value, "off")) && card_link();
            if (want != on) {
                preempt_disable();
                if (want) { netif_set_link_up(&card); dhcp_start(&card); }
                else { dhcp_release_and_stop(&card); netif_set_link_down(&card); }
                preempt_enable();
                on = want;
            }
        }
        /* Files: at once when somebody changes them, else a few times a second. */
        uint32_t f = irq_save(), now = uptime_ticks();
        irq_restore(f);
        if (now - shown >= TIMER_HZ / 4 || (fs_changes("/net") != seen_net && now - shown >= 5)) {
            shown = now;
            char value[8];
            show_status(!(setting("network", value, sizeof value) && !strcmp(value, "off")));
            seen_net = fs_changes("/net");
            update_folder();
        }
        f = irq_save();
        if (!packets) {
            preempt_disable();
            uint32_t ms = sys_timeouts_sleeptime();
            preempt_enable();
            bool busy = false;
            for (int i = 0; i < MAX_CONNECTIONS; i++) if (connections[i].owner) busy = true;
            uint32_t most = busy ? 50 : 250;
            if (ms > most) ms = most;
            task_wait_until(&card_there, uptime_ticks() + ms / 10 + 1);
        }
        irq_restore(f);
    }
}

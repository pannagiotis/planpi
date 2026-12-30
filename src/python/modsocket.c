/* The _socket module: network connections. root/lib/socket.py adds what needs no C. */
#include <string.h>

#include "py/mperrno.h"
#include "py/mphal.h"
#include "py/objstr.h"
#include "py/runtime.h"
#include "py/stream.h"
#include "port.h"

/* Raises what CPython would for an error of net.c. */
MP_NORETURN void planpi_raise_net(int error) {
    if (error == NET_NO_NAME) {
        mp_obj_t args[2] = { MP_OBJ_NEW_SMALL_INT(-2), mp_obj_new_str("Name or service not known", 25) };
        nlr_raise(mp_obj_new_exception_args(&planpi_type_gaierror, 2, args));
    }
    mp_raise_OSError(-error);
}

/* Waits until the connection is ready. False: it may not wait, or not any longer. */
bool planpi_socket_wait(const struct socket *s, int what, uint32_t started) {
    if (s->timeout == 0) return false;
    uint32_t until = started + s->timeout;
    if (s->timeout > 0 && (int32_t)(until - uptime_ticks()) <= 0) return false;
    net_wait(s->handle, what, s->timeout < 0, until);
    mp_handle_pending(MP_HANDLE_PENDING_CALLBACKS_AND_EXCEPTIONS);
    return true;
}

static MP_NORETURN void too_late(const struct socket *s) { planpi_raise_net(s->timeout ? NET_TIMEOUT : NET_AGAIN); }

static struct socket *new_socket(int handle, int kind, int timeout) {
    struct socket *s = mp_obj_malloc_with_finaliser(struct socket, &planpi_type_socket);
    s->handle = handle;
    s->kind = kind;
    s->timeout = timeout;
    return s;
}

static mp_obj_t socket_make_new(const mp_obj_type_t *type, size_t n, size_t n_kw, const mp_obj_t *args) {
    (void)type;
    mp_arg_check_num(n, n_kw, 0, 4, false);
    int kind = n > 1 ? mp_obj_get_int(args[1]) : NET_TCP;
    if (n > 2) mp_obj_get_int(args[2]);         /* the protocol follows from the kind */
    if ((n > 0 && mp_obj_get_int(args[0]) != 2) || kind < NET_TCP || kind > NET_PING) planpi_raise_net(-97 /* EAFNOSUPPORT */);
    if (!limits_network(program->limits)) planpi_forbidden();
    struct socket *s = new_socket(-1, kind, -1);
    while ((s->handle = net_open(kind)) == NET_AGAIN) mp_hal_delay_ms(20);      /* the network is starting */
    if (s->handle < 0) planpi_raise_net(s->handle);
    return MP_OBJ_FROM_PTR(s);
}

/* "1.2.3.4" */
static bool numeric(const char *s, uint32_t *ip) {
    *ip = 0;
    for (int i = 0; i < 4; i++) {
        uint32_t v = 0, digits = 0;
        for (; *s >= '0' && *s <= '9' && digits < 4; s++, digits++) v = v * 10 + *s - '0';
        if (!digits || v > 255 || *s != (i < 3 ? '.' : 0)) return false;
        *ip |= v << 8 * i;
        s++;
    }
    return true;
}

static uint32_t resolve(const char *name, int timeout) {
    uint32_t ip, start = uptime_ticks();
    if (!*name) return 0;
    if (numeric(name, &ip)) return ip;
    if (!strcmp(name, "localhost")) return 0x0100007F;
    if (!strcmp(name, "<broadcast>")) return ~0u;
    if (!limits_network(program->limits)) planpi_forbidden();
    for (;;) {
        int r = net_lookup(name, &ip);
        if (!r) return ip;
        if (r != NET_AGAIN) planpi_raise_net(r);
        uint32_t waited = uptime_ticks() - start;
        if (waited >= 20 * TIMER_HZ || (timeout >= 0 && waited >= (uint32_t)timeout && timeout)) planpi_raise_net(NET_TIMEOUT);
        net_wait(-1, 0, false, uptime_ticks() + 25);
        mp_handle_pending(MP_HANDLE_PENDING_CALLBACKS_AND_EXCEPTIONS);
    }
}

static void allowed(uint32_t ip) {
    if (!limits_address(program->limits, ip)) planpi_forbidden();
}

static uint16_t get_address(mp_obj_t in, uint32_t *ip, int timeout) {
    mp_obj_t *items;
    mp_obj_get_array_fixed_n(in, 2, &items);
    int port = mp_obj_get_int(items[1]);
    if (port < 0 || port > 65535) mp_raise_msg(&mp_type_OverflowError, MP_ERROR_TEXT("port must be 0-65535"));
    *ip = resolve(mp_obj_str_get_str(items[0]), timeout);
    return port;
}

static mp_obj_t address(uint32_t ip, uint16_t port) {
    char text[16];
    ksnprintf(text, sizeof text, "%u.%u.%u.%u", ip & 255, ip >> 8 & 255, ip >> 16 & 255, ip >> 24);
    mp_obj_t t[2] = { mp_obj_new_str(text, strlen(text)), MP_OBJ_NEW_SMALL_INT(port) };
    return mp_obj_new_tuple(2, t);
}

static mp_obj_t socket_connect(mp_obj_t self, mp_obj_t to) {
    struct socket *s = MP_OBJ_TO_PTR(self);
    uint32_t ip, start = uptime_ticks();
    uint16_t port = get_address(to, &ip, s->timeout);
    allowed(ip);
    int r = net_connect(s->handle, ip, port);
    if (r) planpi_raise_net(r);
    while (!net_ready(s->handle, NET_WRITABLE)) {
        if (s->timeout == 0) planpi_raise_net(-MP_EINPROGRESS);
        if (!planpi_socket_wait(s, NET_WRITABLE, start)) too_late(s);
    }
    if ((r = net_error(s->handle))) planpi_raise_net(r);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(connect_obj, socket_connect);

static mp_obj_t socket_bind(mp_obj_t self, mp_obj_t to) {
    struct socket *s = MP_OBJ_TO_PTR(self);
    uint32_t ip;
    uint16_t port = get_address(to, &ip, s->timeout);
    allowed(0);
    int r = net_bind(s->handle, ip, port);
    if (r) planpi_raise_net(r);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(bind_obj, socket_bind);

static mp_obj_t socket_listen(size_t n, const mp_obj_t *args) {
    struct socket *s = MP_OBJ_TO_PTR(args[0]);
    allowed(0);
    int r = net_listen(s->handle, n > 1 ? mp_obj_get_int(args[1]) : 0);
    if (r) planpi_raise_net(r);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(listen_obj, 1, 2, socket_listen);

static mp_obj_t socket_accept(mp_obj_t self) {
    struct socket *s = MP_OBJ_TO_PTR(self), *made = new_socket(-1, NET_TCP, -1);
    uint32_t start = uptime_ticks(), ip;
    uint16_t port;
    while ((made->handle = net_accept(s->handle)) == NET_AGAIN) if (!planpi_socket_wait(s, NET_READABLE, start)) too_late(s);
    if (made->handle < 0) planpi_raise_net(made->handle);
    net_address(made->handle, true, &ip, &port);
    mp_obj_t t[2] = { MP_OBJ_FROM_PTR(made), address(ip, port) };
    return mp_obj_new_tuple(2, t);
}
static MP_DEFINE_CONST_FUN_OBJ_1(accept_obj, socket_accept);

/* Both return a negative error instead of raising, so that streams can use them. */
static int receive(struct socket *s, void *buf, size_t size, bool keep, uint32_t *ip, uint16_t *port) {
    uint32_t start = uptime_ticks();
    for (;;) {
        int r = net_receive(s->handle, buf, size, keep, ip, port);
        if (r != NET_AGAIN) return r;
        if (!planpi_socket_wait(s, NET_READABLE, start)) return s->timeout ? NET_TIMEOUT : NET_AGAIN;
    }
}

static int transmit(struct socket *s, const void *data, size_t size) {
    uint32_t start = uptime_ticks();
    for (;;) {
        int r = net_send(s->handle, data, size);
        if (r != NET_AGAIN || !size) return r == NET_AGAIN ? 0 : r;
        if (!planpi_socket_wait(s, NET_WRITABLE, start)) return s->timeout ? NET_TIMEOUT : NET_AGAIN;
    }
}

static mp_obj_t socket_send(mp_obj_t self, mp_obj_t data) {
    mp_buffer_info_t b;
    mp_get_buffer_raise(data, &b, MP_BUFFER_READ);
    int r = transmit(MP_OBJ_TO_PTR(self), b.buf, b.len);
    if (r < 0) planpi_raise_net(r);
    return MP_OBJ_NEW_SMALL_INT(r);
}
static MP_DEFINE_CONST_FUN_OBJ_2(send_obj, socket_send);

static mp_obj_t socket_sendall(mp_obj_t self, mp_obj_t data) {
    mp_buffer_info_t b;
    for (size_t done = 0;; ) {
        mp_get_buffer_raise(data, &b, MP_BUFFER_READ);      /* again: it may have moved while waiting */
        if (done >= b.len) return mp_const_none;
        int r = transmit(MP_OBJ_TO_PTR(self), (char *)b.buf + done, b.len - done);
        if (r < 0) planpi_raise_net(r);
        done += r;
    }
}
static MP_DEFINE_CONST_FUN_OBJ_2(sendall_obj, socket_sendall);

static mp_obj_t socket_sendto(size_t n, const mp_obj_t *args) {
    struct socket *s = MP_OBJ_TO_PTR(args[0]);
    uint32_t ip;
    uint16_t port = get_address(args[n - 1], &ip, s->timeout);
    mp_buffer_info_t b;
    mp_get_buffer_raise(args[1], &b, MP_BUFFER_READ);
    allowed(ip);
    int r = net_send_to(s->handle, b.buf, b.len, ip, port);
    if (r < 0) planpi_raise_net(r);
    return MP_OBJ_NEW_SMALL_INT(r);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(sendto_obj, 3, 4, socket_sendto);

static mp_obj_t receive_bytes(size_t n, const mp_obj_t *args, uint32_t *ip, uint16_t *port) {
    mp_int_t size = mp_obj_get_int(args[1]);
    if (size < 0) mp_raise_ValueError(MP_ERROR_TEXT("negative buffersize in recv"));
    if (size > (mp_int_t)NET_BUFFER) size = NET_BUFFER;
    vstr_t v;
    vstr_init_len(&v, size);
    int r = receive(MP_OBJ_TO_PTR(args[0]), v.buf, size, n > 2 && mp_obj_get_int(args[2]) & 2, ip, port);
    if (r < 0) planpi_raise_net(r);
    v.len = r;
    return mp_obj_new_bytes_from_vstr(&v);
}

static mp_obj_t socket_recv(size_t n, const mp_obj_t *args) {
    uint32_t ip;
    uint16_t port;
    return receive_bytes(n, args, &ip, &port);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(recv_obj, 2, 3, socket_recv);

static mp_obj_t socket_recvfrom(size_t n, const mp_obj_t *args) {
    uint32_t ip = 0;
    uint16_t port = 0;
    mp_obj_t t[2] = { receive_bytes(n, args, &ip, &port) };
    t[1] = address(ip, port);
    return mp_obj_new_tuple(2, t);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(recvfrom_obj, 2, 3, socket_recvfrom);

static mp_obj_t socket_settimeout(mp_obj_t self, mp_obj_t seconds) {
    struct socket *s = MP_OBJ_TO_PTR(self);
    if (seconds == mp_const_none) { s->timeout = -1; return mp_const_none; }
    mp_float_t v = mp_obj_get_float(seconds);
    if (!(v >= 0)) mp_raise_ValueError(MP_ERROR_TEXT("Timeout value out of range"));
    s->timeout = v == 0 ? 0 : v > 1000000 ? 1000000 * TIMER_HZ : (int)(v * TIMER_HZ) + 1;
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(settimeout_obj, socket_settimeout);

static mp_obj_t socket_gettimeout(mp_obj_t self) {
    struct socket *s = MP_OBJ_TO_PTR(self);
    return s->timeout < 0 ? mp_const_none : mp_obj_new_float((mp_float_t)s->timeout / TIMER_HZ);
}
static MP_DEFINE_CONST_FUN_OBJ_1(gettimeout_obj, socket_gettimeout);

static mp_obj_t socket_setblocking(mp_obj_t self, mp_obj_t yes) {
    ((struct socket *)MP_OBJ_TO_PTR(self))->timeout = mp_obj_is_true(yes) ? -1 : 0;
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(setblocking_obj, socket_setblocking);

/* Nothing can be set; the port of a server can always be used again. */
static mp_obj_t socket_setsockopt(size_t n, const mp_obj_t *args) { (void)n; (void)args; return mp_const_none; }
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(setsockopt_obj, 4, 4, socket_setsockopt);

static mp_obj_t socket_getsockopt(size_t n, const mp_obj_t *args) {
    (void)n;
    return MP_OBJ_NEW_SMALL_INT(mp_obj_get_int(args[2]) == 4 /* SO_ERROR */ ? -net_error(((struct socket *)MP_OBJ_TO_PTR(args[0]))->handle) : 0);
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(getsockopt_obj, 3, 4, socket_getsockopt);

static mp_obj_t name_of(mp_obj_t self, bool other) {
    uint32_t ip;
    uint16_t port;
    int r = net_address(((struct socket *)MP_OBJ_TO_PTR(self))->handle, other, &ip, &port);
    if (r) planpi_raise_net(r);
    return address(ip, port);
}
static mp_obj_t socket_getpeername(mp_obj_t self) { return name_of(self, true); }
static MP_DEFINE_CONST_FUN_OBJ_1(getpeername_obj, socket_getpeername);
static mp_obj_t socket_getsockname(mp_obj_t self) { return name_of(self, false); }
static MP_DEFINE_CONST_FUN_OBJ_1(getsockname_obj, socket_getsockname);

static mp_obj_t socket_shutdown(mp_obj_t self, mp_obj_t how) {
    struct socket *s = MP_OBJ_TO_PTR(self);
    int r = mp_obj_get_int(how) ? net_shutdown(s->handle) : 0;
    if (r) planpi_raise_net(r);
    return mp_const_none;
}
static MP_DEFINE_CONST_FUN_OBJ_2(shutdown_obj, socket_shutdown);

static mp_obj_t socket_fileno(mp_obj_t self) { return MP_OBJ_NEW_SMALL_INT(((struct socket *)MP_OBJ_TO_PTR(self))->handle); }
static MP_DEFINE_CONST_FUN_OBJ_1(fileno_obj, socket_fileno);

/* ---- as a stream ---- */
static mp_uint_t stream_result(int r, int *errcode) {
    if (r >= 0) return r;
    *errcode = -r;
    return MP_STREAM_ERROR;
}

static mp_uint_t socket_read(mp_obj_t self, void *buf, mp_uint_t size, int *errcode) {
    uint32_t ip;
    uint16_t port;
    return stream_result(receive(MP_OBJ_TO_PTR(self), buf, size, false, &ip, &port), errcode);
}

static mp_uint_t socket_write(mp_obj_t self, const void *buf, mp_uint_t size, int *errcode) {
    return stream_result(transmit(MP_OBJ_TO_PTR(self), buf, size), errcode);
}

static mp_uint_t socket_ioctl(mp_obj_t self, mp_uint_t request, uintptr_t arg, int *errcode) {
    struct socket *s = MP_OBJ_TO_PTR(self);
    if (request == MP_STREAM_CLOSE) {
        if (s->handle >= 0) net_close(s->handle);
        s->handle = -1;
        return 0;
    }
    if (request == MP_STREAM_POLL) return s->handle < 0 ? MP_STREAM_POLL_NVAL : (mp_uint_t)net_ready(s->handle, arg);
    *errcode = MP_EINVAL;
    return MP_STREAM_ERROR;
}

static void socket_print(const mp_print_t *print, mp_obj_t self, mp_print_kind_t kind) {
    (void)kind;
    mp_printf(print, "<socket fd=%d type=%d>", ((struct socket *)MP_OBJ_TO_PTR(self))->handle, ((struct socket *)MP_OBJ_TO_PTR(self))->kind);
}

static const mp_rom_map_elem_t socket_locals_table[] = {
    { MP_ROM_QSTR(MP_QSTR_connect), MP_ROM_PTR(&connect_obj) },
    { MP_ROM_QSTR(MP_QSTR_bind), MP_ROM_PTR(&bind_obj) },
    { MP_ROM_QSTR(MP_QSTR_listen), MP_ROM_PTR(&listen_obj) },
    { MP_ROM_QSTR(MP_QSTR_accept), MP_ROM_PTR(&accept_obj) },
    { MP_ROM_QSTR(MP_QSTR_send), MP_ROM_PTR(&send_obj) },
    { MP_ROM_QSTR(MP_QSTR_sendall), MP_ROM_PTR(&sendall_obj) },
    { MP_ROM_QSTR(MP_QSTR_sendto), MP_ROM_PTR(&sendto_obj) },
    { MP_ROM_QSTR(MP_QSTR_recv), MP_ROM_PTR(&recv_obj) },
    { MP_ROM_QSTR(MP_QSTR_recvfrom), MP_ROM_PTR(&recvfrom_obj) },
    { MP_ROM_QSTR(MP_QSTR_recv_into), MP_ROM_PTR(&mp_stream_readinto1_obj) },
    { MP_ROM_QSTR(MP_QSTR_settimeout), MP_ROM_PTR(&settimeout_obj) },
    { MP_ROM_QSTR(MP_QSTR_gettimeout), MP_ROM_PTR(&gettimeout_obj) },
    { MP_ROM_QSTR(MP_QSTR_setblocking), MP_ROM_PTR(&setblocking_obj) },
    { MP_ROM_QSTR(MP_QSTR_setsockopt), MP_ROM_PTR(&setsockopt_obj) },
    { MP_ROM_QSTR(MP_QSTR_getsockopt), MP_ROM_PTR(&getsockopt_obj) },
    { MP_ROM_QSTR(MP_QSTR_getpeername), MP_ROM_PTR(&getpeername_obj) },
    { MP_ROM_QSTR(MP_QSTR_getsockname), MP_ROM_PTR(&getsockname_obj) },
    { MP_ROM_QSTR(MP_QSTR_shutdown), MP_ROM_PTR(&shutdown_obj) },
    { MP_ROM_QSTR(MP_QSTR_fileno), MP_ROM_PTR(&fileno_obj) },
    { MP_ROM_QSTR(MP_QSTR_read), MP_ROM_PTR(&mp_stream_read_obj) },
    { MP_ROM_QSTR(MP_QSTR_readinto), MP_ROM_PTR(&mp_stream_readinto_obj) },
    { MP_ROM_QSTR(MP_QSTR_readline), MP_ROM_PTR(&mp_stream_unbuffered_readline_obj) },
    { MP_ROM_QSTR(MP_QSTR_write), MP_ROM_PTR(&mp_stream_write_obj) },
    { MP_ROM_QSTR(MP_QSTR_close), MP_ROM_PTR(&mp_stream_close_obj) },
    { MP_ROM_QSTR(MP_QSTR___del__), MP_ROM_PTR(&mp_stream_close_obj) },
    { MP_ROM_QSTR(MP_QSTR___enter__), MP_ROM_PTR(&mp_identity_obj) },
    { MP_ROM_QSTR(MP_QSTR___exit__), MP_ROM_PTR(&mp_stream___exit___obj) },
};
static MP_DEFINE_CONST_DICT(socket_locals, socket_locals_table);
static const mp_stream_p_t socket_stream = { .read = socket_read, .write = socket_write, .ioctl = socket_ioctl };
MP_DEFINE_CONST_OBJ_TYPE(planpi_type_socket, MP_QSTR_socket, MP_TYPE_FLAG_NONE,
    make_new, socket_make_new, print, socket_print, protocol, &socket_stream, locals_dict, &socket_locals);

/* lookup(name[, seconds]): its address, "1.2.3.4" */
static mp_obj_t socket_lookup(size_t n, const mp_obj_t *args) {
    int timeout = n > 1 ? (int)(MIN(MAX(mp_obj_get_float(args[1]), 0.01), 1000) * TIMER_HZ) : -1;
    return ((mp_obj_tuple_t *)MP_OBJ_TO_PTR(address(resolve(mp_obj_str_get_str(args[0]), timeout), 0)))->items[0];
}
static MP_DEFINE_CONST_FUN_OBJ_VAR_BETWEEN(lookup_obj, 1, 2, socket_lookup);

static const mp_rom_map_elem_t socket_globals_table[] = {
    { MP_ROM_QSTR(MP_QSTR___name__), MP_ROM_QSTR(MP_QSTR__socket) },
    { MP_ROM_QSTR(MP_QSTR_socket), MP_ROM_PTR(&planpi_type_socket) },
    { MP_ROM_QSTR(MP_QSTR_gaierror), MP_ROM_PTR(&planpi_type_gaierror) },
    { MP_ROM_QSTR(MP_QSTR_lookup), MP_ROM_PTR(&lookup_obj) },
};
static MP_DEFINE_CONST_DICT(socket_globals, socket_globals_table);
const mp_obj_module_t socket_module = { .base = { &mp_type_module }, .globals = (mp_obj_dict_t *)&socket_globals };
MP_REGISTER_MODULE(MP_QSTR__socket, socket_module);

/* Opt-in transport for the native Moonlight engine. USB loopback and
 * a pinned, ephemeral TLS listener restricted to the active streaming host. */
#import <UIKit/UIKit.h>
#import <Limelight.h>
#import "../Stream/WorkbenchCapture.h"
#include <sys/socket.h>
#include <netinet/in.h>
#include <arpa/inet.h>
#include <unistd.h>
#include <openssl/ssl.h>
#include <openssl/x509.h>
#include <openssl/ec.h>
#include <openssl/pem.h>

typedef NSDictionary * (^WBHandler)(NSString *, NSDictionary *);

static SSL_CTX *WBCreateTLS(NSString **fingerprint, NSDictionary **identity) {
    EVP_PKEY_CTX *keygen = EVP_PKEY_CTX_new_id(EVP_PKEY_EC, NULL);
    EVP_PKEY *key = NULL;
    X509 *cert = NULL;
    SSL_CTX *ctx = NULL;
    NSMutableString *hex = nil;
    BIO *certBio = NULL, *keyBio = NULL;
    if (!keygen || EVP_PKEY_keygen_init(keygen) <= 0 ||
        EVP_PKEY_CTX_set_ec_paramgen_curve_nid(keygen, NID_X9_62_prime256v1) <= 0 ||
        EVP_PKEY_keygen(keygen, &key) <= 0) goto done;
    cert = X509_new();
    if (!cert) goto done;
    X509_set_version(cert, 2);
    ASN1_INTEGER_set(X509_get_serialNumber(cert), 1);
    X509_gmtime_adj(X509_getm_notBefore(cert), -60);
    X509_gmtime_adj(X509_getm_notAfter(cert), 86400);
    X509_set_pubkey(cert, key);
    X509_NAME *name = X509_get_subject_name(cert);
    X509_NAME_add_entry_by_txt(name, "CN", MBSTRING_ASC, (const unsigned char *)"Device Workbench", -1, -1, 0);
    X509_set_issuer_name(cert, name);
    if (!X509_sign(cert, key, EVP_sha256())) goto done;
    ctx = SSL_CTX_new(TLS_server_method());
    if (!ctx) goto done;
    unsigned char digest[EVP_MAX_MD_SIZE];
    unsigned int length = 0;
    if (!SSL_CTX_set_min_proto_version(ctx, TLS1_2_VERSION) ||
        SSL_CTX_use_certificate(ctx, cert) != 1 || SSL_CTX_use_PrivateKey(ctx, key) != 1 ||
        SSL_CTX_check_private_key(ctx) != 1 || X509_digest(cert, EVP_sha256(), digest, &length) != 1) {
        SSL_CTX_free(ctx);
        ctx = NULL;
        goto done;
    }
    hex = [NSMutableString stringWithCapacity:length*2];
    for (unsigned int i=0;i<length;i++) [hex appendFormat:@"%02x",digest[i]];
    *fingerprint = hex;
    if (identity) {
        certBio = BIO_new(BIO_s_mem());
        keyBio = BIO_new(BIO_s_mem());
        if (certBio && keyBio && PEM_write_bio_X509(certBio, cert) == 1 &&
            PEM_write_bio_PrivateKey(keyBio,key,NULL,NULL,0,NULL,NULL) == 1) {
            char *certData = NULL, *keyData = NULL;
            long certLength = BIO_get_mem_data(certBio,&certData);
            long keyLength = BIO_get_mem_data(keyBio,&keyData);
            if (certLength > 0 && keyLength > 0) {
                *identity = @{@"certificate":[[NSString alloc] initWithBytes:certData length:certLength encoding:NSUTF8StringEncoding],
                              @"private_key":[[NSString alloc] initWithBytes:keyData length:keyLength encoding:NSUTF8StringEncoding],
                              @"fingerprint":hex};
            }
        }
    }
done:
    if (certBio) BIO_free(certBio);
    if (keyBio) BIO_free(keyBio);
    if (cert) X509_free(cert);
    if (key) EVP_PKEY_free(key);
    if (keygen) EVP_PKEY_CTX_free(keygen);
    return ctx;
}

__attribute__((visibility("default"))) NSDictionary *WBGenerateTLSIdentity(void) {
    NSDictionary *identity = nil;
    NSString *fingerprint = nil;
    SSL_CTX *context = WBCreateTLS(&fingerprint, &identity);
    if (context) SSL_CTX_free(context);
    return identity;
}

@interface WorkbenchBridge : NSObject
@property(nonatomic, readonly) NSString *token;
@property(nonatomic, readonly) NSString *fingerprint;
- (BOOL)start:(WBHandler)handler host:(NSString *)host;
- (void)stop;
@end

@implementation WorkbenchBridge {
    dispatch_source_t _usbListener;
    dispatch_source_t _tlsListener;
    NSString *_token;
    NSString *_fingerprint;
}
- (NSString *)token { return _token; }
- (NSString *)fingerprint { return _fingerprint; }

- (dispatch_source_t)listenerOnPort:(uint16_t)port
                         address:(uint32_t)address
                            peer:(uint32_t)peer
                             tls:(SSL_CTX *)tls
                         handler:(WBHandler)handler {
    int fd = socket(AF_INET, SOCK_STREAM, 0);
    if (fd < 0) return nil;
    int yes = 1;
    setsockopt(fd, SOL_SOCKET, SO_REUSEADDR, &yes, sizeof(yes));
    struct sockaddr_in endpoint = {0};
    endpoint.sin_len = sizeof(endpoint);
    endpoint.sin_family = AF_INET;
    endpoint.sin_port = htons(port);
    endpoint.sin_addr.s_addr = address;
    if (bind(fd, (struct sockaddr *)&endpoint, sizeof(endpoint)) || listen(fd, 2)) {
        close(fd);
        return nil;
    }
    NSString *token = _token;
    dispatch_queue_t queue = dispatch_queue_create("workbench.transport", DISPATCH_QUEUE_SERIAL);
    dispatch_source_t listener = dispatch_source_create(DISPATCH_SOURCE_TYPE_READ, fd, 0, queue);
    __weak WorkbenchBridge *weakSelf = self;
    dispatch_source_set_event_handler(listener, ^{
        struct sockaddr_in clientAddress = {0};
        socklen_t addressLength = sizeof(clientAddress);
        int client = accept(fd, (struct sockaddr *)&clientAddress, &addressLength);
        if (client < 0) return;
        if (tls && clientAddress.sin_addr.s_addr != peer) { close(client); return; }
        struct timeval timeout = {3, 0};
        setsockopt(client, SOL_SOCKET, SO_RCVTIMEO, &timeout, sizeof(timeout));
        setsockopt(client, SOL_SOCKET, SO_SNDTIMEO, &timeout, sizeof(timeout));
        setsockopt(client, SOL_SOCKET, SO_NOSIGPIPE, &yes, sizeof(yes));
        SSL *encrypted = NULL;
        if (tls) {
            encrypted = SSL_new(tls);
            if (!encrypted || SSL_set_fd(encrypted, client) != 1 || SSL_accept(encrypted) != 1) {
                if (encrypted) SSL_free(encrypted);
                close(client);
                return;
            }
        }
        NSMutableData *request = [NSMutableData data];
        NSData *delimiter = [@"\r\n\r\n" dataUsingEncoding:NSASCIIStringEncoding];
        NSString *head = nil;
        NSUInteger offset = 0, length = 0;
        char buffer[2048];
        while (request.length < 16384) {
            ssize_t n = encrypted ? SSL_read(encrypted, buffer, sizeof(buffer)) : recv(client, buffer, sizeof(buffer), 0);
            if (n <= 0) break;
            [request appendBytes:buffer length:n];
            if (!head) {
                NSRange r = [request rangeOfData:delimiter options:0 range:NSMakeRange(0, request.length)];
                if (r.location == NSNotFound) continue;
                offset = NSMaxRange(r);
                head = [[NSString alloc] initWithData:[request subdataWithRange:NSMakeRange(0, r.location)] encoding:NSUTF8StringEncoding];
                for (NSString *line in [head componentsSeparatedByString:@"\r\n"]) {
                    if ([line.lowercaseString hasPrefix:@"content-length:"]) length = [[line substringFromIndex:15] integerValue];
                }
                if (length > 8192) break;
            }
            if (head && request.length >= offset + length) break;
        }
        NSDictionary *result = nil;
        NSString *auth = [NSString stringWithFormat:@"Authorization: Bearer %@", token];
        NSArray *lines = [head componentsSeparatedByString:@"\r\n"];
        if ([lines containsObject:auth] && length <= 8192 && offset <= request.length && request.length - offset >= length) {
            NSArray *parts = [lines.firstObject componentsSeparatedByString:@" "];
            if (parts.count == 3) {
                NSString *route = [NSString stringWithFormat:@"%@ %@", parts[0], parts[1]];
                id body = length ? [NSJSONSerialization JSONObjectWithData:[request subdataWithRange:NSMakeRange(offset, length)] options:0 error:nil] : @{};
                if ([body isKindOfClass:NSDictionary.class]) {
                    __block NSDictionary *answer = nil;
                    dispatch_sync(dispatch_get_main_queue(), ^{
                        if ([weakSelf.token isEqualToString:token]) answer = handler(route, body);
                    });
                    result = answer;
                    if ([route isEqualToString:@"GET /frame"] && answer) {
                        result = WBMLCaptureFrame();
                        __block BOOL stillAuthorized = NO;
                        dispatch_sync(dispatch_get_main_queue(), ^{
                            stillAuthorized = [weakSelf.token isEqualToString:token];
                        });
                        if (!stillAuthorized) result = nil;
                    }
                }
            }
        }
        NSData *data = [NSJSONSerialization dataWithJSONObject:result ?: @{@"error": @"request rejected"} options:0 error:nil];
        NSString *header = [NSString stringWithFormat:@"HTTP/1.1 %@\r\nContent-Type: application/json\r\nContent-Length: %lu\r\nConnection: close\r\n\r\n", result ? @"200 OK" : @"403 Forbidden", (unsigned long)data.length];
        NSMutableData *response = [[header dataUsingEncoding:NSUTF8StringEncoding] mutableCopy];
        [response appendData:data];
        const char *bytes = response.bytes;
        NSUInteger sent = 0;
        while (sent < response.length) {
            size_t count = MIN((NSUInteger)16384,response.length-sent);
            ssize_t n = encrypted ? SSL_write(encrypted, bytes + sent, (int)count) : send(client, bytes + sent, count, 0);
            if (n <= 0) break;
            sent += n;
        }
        if (encrypted) SSL_free(encrypted);
        close(client);
    });
    dispatch_source_set_cancel_handler(listener, ^{ close(fd); if (tls) SSL_CTX_free(tls); });
    dispatch_resume(listener);
    return listener;
}

- (BOOL)start:(WBHandler)handler host:(NSString *)host {
    if (_token) return YES;
    _token = [[NSUUID UUID] UUIDString];
    _usbListener = [self listenerOnPort:8767 address:htonl(INADDR_LOOPBACK) peer:0 tls:NULL handler:handler];
    // IPv4-only LAN prototype. Only the actual streaming host may connect.
    NSString *ip = [[host componentsSeparatedByString:@":"] firstObject];
    struct in_addr allowed = {0};
    if (inet_pton(AF_INET, ip.UTF8String, &allowed) == 1) {
        NSString *fingerprint = nil;
        SSL_CTX *tls = WBCreateTLS(&fingerprint, NULL);
        if (tls) {
            _tlsListener = [self listenerOnPort:8768 address:htonl(INADDR_ANY) peer:allowed.s_addr tls:tls handler:handler];
            if (_tlsListener) _fingerprint = fingerprint;
            else SSL_CTX_free(tls);
        }
    }
    if (!_usbListener && !_tlsListener) { _token = nil; return NO; }
    return YES;
}
- (void)stop {
    _token = nil;
    _fingerprint = nil;
    if (_usbListener) { dispatch_source_cancel(_usbListener); _usbListener = nil; }
    if (_tlsListener) { dispatch_source_cancel(_tlsListener); _tlsListener = nil; }
}
- (void)dealloc { [self stop]; }
@end



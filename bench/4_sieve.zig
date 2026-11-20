const std = @import("std");

pub fn main() !void {
    var limit_store: i64 = 20000000;
    const limit_ptr: *volatile i64 = &limit_store;
    const limit: i64 = limit_ptr.*;
    var gpa = std.heap.GeneralPurposeAllocator(.{}){};
    defer _ = gpa.deinit();
    const allocator = gpa.allocator();
    const composite = try allocator.alloc(u8, @intCast(limit + 1));
    defer allocator.free(composite);
    @memset(composite, 0);
    var a: i64 = 2;
    while (a * a <= limit) : (a += 1) {
        if (composite[@intCast(a)] == 0) {
            var b: i64 = a * a;
            while (b <= limit) : (b += a) composite[@intCast(b)] = 1;
        }
    }
    var primes: i64 = 0;
    var i: i64 = 2;
    while (i <= limit) : (i += 1) if (composite[@intCast(i)] == 0) {
        primes += 1;
    };
    const stdout = std.io.getStdOut().writer();
    try stdout.print("{d}\n", .{primes});
}

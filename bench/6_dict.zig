const std = @import("std");

const SIZE: i64 = 2097152;
var keys: []i64 = undefined;
var vals: []i64 = undefined;
var used: []u8 = undefined;

fn slot(key: i64) i64 {
    var r: i64 = @rem(key * 40503, SIZE);
    while (used[@intCast(r)] != 0 and keys[@intCast(r)] != key) r = @rem(r + 1, SIZE);
    return r;
}

pub fn main() !void {
    var gpa = std.heap.GeneralPurposeAllocator(.{}){};
    defer _ = gpa.deinit();
    const allocator = gpa.allocator();
    keys = try allocator.alloc(i64, @intCast(SIZE));
    vals = try allocator.alloc(i64, @intCast(SIZE));
    used = try allocator.alloc(u8, @intCast(SIZE));
    defer allocator.free(keys);
    defer allocator.free(vals);
    defer allocator.free(used);
    @memset(keys, 0);
    @memset(vals, 0);
    @memset(used, 0);
    var count: i64 = 0;
    var sum: i64 = 0;
    var missing: i64 = 0;
    var n_store: i64 = 1000000;
    const n_ptr: *volatile i64 = &n_store;
    const n: i64 = n_ptr.*;
    var i: i64 = 0;
    while (i < n) : (i += 1) {
        const k: i64 = @rem(i * 7919, 10000019);
        const r = slot(k);
        if (used[@intCast(r)] == 0) {
            used[@intCast(r)] = 1;
            keys[@intCast(r)] = k;
            count += 1;
        }
        vals[@intCast(r)] = i;
    }
    i = 0;
    while (i < n) : (i += 1) sum += vals[@intCast(slot(@rem(i * 7919, 10000019)))];
    i = 0;
    while (i < n) : (i += 1) {
        if (used[@intCast(slot(10000019 + i))] == 0) missing += 1;
    }
    const stdout = std.io.getStdOut().writer();
    try stdout.print("{d} {d} {d}\n", .{ count, sum, missing });
}

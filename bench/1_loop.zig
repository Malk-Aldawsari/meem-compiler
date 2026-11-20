const std = @import("std");

pub fn main() !void {
    var sum: i64 = 0;
    var i: i64 = 0;
    while (i < 300000000) : (i += 1) sum += @rem(i, 7) * 3 + @rem(i, 3);
    const stdout = std.io.getStdOut().writer();
    try stdout.print("{d}\n", .{sum});
}

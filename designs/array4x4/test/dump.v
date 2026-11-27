// Second Icarus root (-s dump): writes a VCD of the whole design for Die Studio's Waves view.
module dump;
  initial begin
    $dumpfile("array4x4.vcd");
    $dumpvars(0, array4x4);
  end
endmodule

import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
plt.rcParams["font.family"]="DejaVu Sans"
A=["Клиент","Онлайн бет /\nМенеджер","Бизнес-ережелер\n(rental.py)","Дерекқор"]; X=[1,3.6,6.2,8.8]
M=[(0,1,"Кезең мен класты таңдау"),(1,2,"available_cars(кезең, класс)"),(2,3,"Брондау мен ТО қиылыстарын іздеу"),(3,2,"бос көліктер",1),(2,1,"көліктер + quote()",1),
 (0,1,"Көлікті таңдау, деректер, ЖСН"),(1,2,"create_booking()"),(2,2,"valid_iin, check_customer, is_available"),(2,3,"INSERT bookings (reserved)"),(1,0,"Брондау №, сомасы",1),
 (0,1,"Кеңседе төлем + кепіл"),(1,2,"checkout(жүріс, жанармай)"),(2,3,"bookings=active, cars=rented"),
 (0,1,"Көлікті қайтару"),(1,2,"checkin(жүріс, жанармай, зақым)"),(2,2,"return_charges(): кешігу, км, отын"),(2,3,"bookings=completed, cars=available/ТО"),(1,0,"Қосымша төлем, кепілді қайтару",1)]
H=len(M)*0.56+1.6; fig,ax=plt.subplots(figsize=(12,H)); ax.set_xlim(0,10.4); ax.set_ylim(-H+0.4,0.8); ax.axis("off")
for x,a in zip(X,A):
    ax.add_patch(plt.Rectangle((x-0.95,-0.15),1.9,0.85,fc="#f4f7fd",ec="#1a56db",lw=1.4)); ax.text(x,0.27,a,ha="center",va="center",fontsize=10,weight="bold"); ax.plot([x,x],[-0.15,-H+0.5],ls="--",c="#a0aec0",lw=1)
y=-0.7
for m in M:
    a,b,t=m[0],m[1],m[2]; ret=len(m)>3
    if a==b:
        ax.annotate("",xy=(X[a]+0.05,y-0.22),xytext=(X[a]+0.05,y),arrowprops=dict(arrowstyle="->",connectionstyle="bar,fraction=-0.6",color="#1a56db")); ax.text(X[a]+0.65,y-0.11,t,fontsize=8.5,va="center",color="#1a56db")
    else:
        ax.annotate("",xy=(X[b],y),xytext=(X[a],y),arrowprops=dict(arrowstyle="->",color="#4a5568",ls="--" if ret else "-",lw=1.2)); ax.text((X[a]+X[b])/2,y+0.08,t,ha="center",fontsize=8.5)
    y-=0.56
fig.savefig("../08_sequence.png",dpi=150,bbox_inches="tight")
